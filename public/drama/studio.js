const $ = id => document.getElementById(id);
const emptyActors = $('actors').innerHTML;
const emptySynopsis = $('synopsis').innerHTML;
const emptyPreview = $('preview').innerHTML, emptyDescription = $('scene-description').innerHTML;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let project=null, selected='s1', view='image', health=null, projects=[], showcase=null, uploadActor=null, uploadVoiceActor=null, polling=false, lastJSON='', editorKey='', toastTimer;
let routeInitialized=false, directorSceneKey='',plannerChoice='',plannerOptionsKey='';
let editingActor=null, candidateMarkupKey='', editingProject=null, projectEpoch=0, addingAfter=null, candidateScene=null, sceneCandidateKey='';
let lockedCount=0,hiddenCount=0,visibilityBusy=false,deletingProject=null,deletionPreview=null,deletionBusy=false;
const cameraLabels={locked:'고정',push:'다가가기',pull:'멀어지기',pan:'좌우 패닝',tilt:'상하 틸트',track:'옆으로 따라가기',orbit:'짧은 아크'};
const shotLabels={wide:'와이드',medium:'미디엄',close:'클로즈업',detail:'디테일',two_shot:'투샷',over_shoulder:'어깨 너머'};
const angleLabels={three_quarter:'사선 3/4',side:'측면',low:'로우 앵글',high:'하이 앵글',front:'정면'};
const scene = () => project?.scenes.find(s=>s.id===selected);
const sceneJobKinds=new Set(['image','image_candidates','video','dub','upscale','direction','image_repair','continuity_check']);
const actorJobKinds=new Set(['character','voice_candidate']);
const submitting=new Map();
const activeJobs=()=>[...(project?.jobs||[]).filter(j=>['queued','running'].includes(j.state)),...Array.from(submitting.values()).filter(j=>j.projectId===project?.id)];
const busy = () => activeJobs().length>0;
const sceneBusy=(id=selected)=>activeJobs().some(j=>!actorJobKinds.has(j.kind)&&(!sceneJobKinds.has(j.kind)||!j.target||j.target===id));
const actorBusy=id=>activeJobs().some(j=>!sceneJobKinds.has(j.kind)&&(!actorJobKinds.has(j.kind)||!j.target||j.target===id));
const requestBusy=(kind,target='')=>sceneJobKinds.has(kind)&&target?sceneBusy(target):busy();
const readOnly = () => !!project?.readOnly;
const canSpeak = a => a.voiceEnabled!==false&&a.kind!=='object';
const isHuman = a => a.kind ? a.kind==='human' : !/슬라임|slime creature|non[- ]human|blob[- ]like body/i.test(`${a.name} ${a.description} ${a.visualPrompt}`);
function routeProblem(targets){return ['video','kandinsky6'].includes($('generation-route').value)&&targets.some(s=>Number(s?.generationDuration??s?.editDuration??5)>5.2)?'긴 장면은 H3 또는 FastH3를 선택해 주세요. 현재 이미지→영상 경로는 약 5초 원본입니다.':'';}
function showRouteHelp(targets){
 const issue=routeProblem(targets);$('route-help').hidden=!issue;$('route-help-text').textContent=issue;return !!issue;
}
const jobNames={world_proposal:'세계관 변경안 정리',image_repair:'현재 이미지 수정 후보',continuity_check:'시각 연속성 검사',produce:'한 편 자동 제작',voice_candidate:'배우 목소리 후보',quality_case:'모델 영상 품질 비교',quality_voice_case:'배우 목소리 비교',quality_image_case:'배우 이미지 비교',quality_verify_dialogue:'전체 대화 음성 검사',image_candidates:'이미지 후보',plan:'시나리오 구성',character:'새 캐릭터 후보',direction:'연출 제안',cast:'캐릭터 기준 이미지',storyboard:'장면 이미지',image:'장면 이미지',video:'장면 영상',voices:'배우 기준 목소리',dub:'대사·입 모양',export:'최종 영상 연결',upscale:'선택 장면 업스케일',benchmark:'모델 비교'};
function nextStep(){
 if(!project?.scenes.length||readOnly())return null;
 const images=project.scenes.filter(s=>s.image).length, videos=project.scenes.filter(s=>s.video).length, count=project.scenes.length;
 if(project.actors.some(a=>!a.portrait))return {kind:'cast',title:'시나리오 준비됨 · 캐릭터 캐스팅',note:'기준 캐릭터를 먼저 만드세요. 각 캐릭터의 후보를 원하는 만큼 생성하고 선택할 수 있습니다.',button:'✦ 캐릭터 기준 이미지 먼저 만들기'};
 if(images<count)return {kind:'storyboard',title:`캐릭터 준비됨 · 장면 이미지 ${images}/${count}`,note:busy()?'장면 이미지를 생성하고 있습니다. 완성되는 장면부터 이 화면에 나타납니다.':'캐릭터의 ‘후보 만들기·선택’에서 외형을 확인한 뒤 확정하세요. 확정한 외형으로 장면을 만듭니다.',button:images?'누락된 장면 이미지 생성':`✓ 캐릭터 확정 · 장면 ${count}장 생성`};
 if(videos<count)return {kind:'video',title:`이미지 ${images}/${count}장 준비됨 · 영상 ${videos}/${count}`,note:'장면 이미지를 확인한 다음 영상 생성을 시작하세요. 선택한 영상 모델에 따라 수십 분이 걸립니다.',button:'▷ 전체 영상 만들기'};
 if(project.scenes.some(s=>s.dialogue?.trim()&&!s.dubbedVideo))return {kind:'dub',title:`영상 ${videos}/${count}장 준비됨 · 음성 작업 전`,note:'음성과 입 모양 생성은 사람 화자 한 명의 얼굴이 보이는 장면으로 검증했습니다.',button:'♫ 전체 대사·입 모양 생성'};
 return {kind:'export',title:project.export?.isDraft?'한 편 초안 준비됨 · 검토 대기':'영상·음성 준비됨',note:project.export?.isDraft?'자동 제작한 초안입니다. 영상·대사·배우 목소리와 입 모양을 확인해 주세요.':project.export?'완성 영상을 열거나 원본을 내려받을 수 있습니다.':'장면을 연결하고 한국어 자막을 추가하세요.',button:project.export?`↗ ${project.export.isDraft?'초안':'완성'} 영상 열기`:'↗ 최종 영상 연결'};
}
const url = name => project?.readOnly ? `/api/showcase/media/${encodeURIComponent(name)}` : `/api/projects/${project.id}/media/${encodeURIComponent(name)}`;
const toast = text => { $('toast').textContent=text; $('toast').hidden=false; clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('toast').hidden=true,6500); };
async function api(path, options={}) {
  const response=await fetch(path,{...options,headers:{...(options.body instanceof Blob?{}:{'Content-Type':'application/json'}),...options.headers}});
  if(response.status===423&&!path.endsWith('/lock')){localStorage.removeItem('sceneProject');location.replace('/?new=1');throw new Error('잠긴 프로젝트입니다. 보관함에서 열어 주세요.');}
  if(response.status===401){location.replace('/login?next='+encodeURIComponent(location.pathname+location.search));throw new Error('다시 로그인해 주세요.');}
  if(!response.ok){let body;try{body=await response.json();}catch{body={};}throw new Error(typeof body.detail==='string'?body.detail:'요청을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.');}
  return response.json();
}
const attempt = fn => async (...args) => {try{await fn(...args);}catch(e){toast(e.message);}};
function shotQueueLabel(s){
 const job=activeJobs().find(j=>j.target===s.id);
 return job?`${job.state==='running'?'생성 중':'대기 중'} · ${jobNames[job.kind]||job.kind}`:s.video?'▷ 영상 완성':s.image?'이미지 완성':s.status==='imaging'?'이미지 생성 중':s.status==='animating'?'영상 생성 중':'장면 구성';
}
function renderQueue(){
 const jobs=activeJobs();$('queue-list').hidden=!jobs.length;
 $('queue-list').innerHTML=jobs.length?`<strong>실행·대기 ${jobs.length}건</strong><p>${jobs.every(j=>j.kind==='world_proposal')?'세계관은 Bedrock에서 정리합니다. 원문과 기존 설정은 보관됩니다.':'다른 장면도 요청할 수 있습니다. GPU 추론은 한 번에 한 작업씩 처리합니다.'}</p>${jobs.map(j=>{const index=project.scenes.findIndex(s=>s.id===j.target);const actor=project.actors.find(a=>a.id===j.target);const target=actor?actor.name:index<0?'프로젝트 전체':`장면 ${index+1}`;return `<div><span>${esc(target)} · ${esc(jobNames[j.kind]||j.kind)}</span><b>${j.state==='running'?'실행 중':j.state==='submitting'?'요청 중':'대기 중'}</b></div>`;}).join('')}`:'';
}
function currentJob(){const jobs=project?.jobs||[];return jobs.find(j=>j.state==='running')||jobs.find(j=>j.state==='queued')||jobs.at(-1);}
function checkLabel(check){if(!check)return '생성 전';return check.status==='matched'?'유사도 확인':'직접 검토 필요';}
function checkClass(check){return check?.status==='matched'?'green':'amber';}
function clockTime(seconds){const n=Math.round(seconds);return `${String(Math.floor(n/60)).padStart(2,'0')}:${String(n%60).padStart(2,'0')}`;}
let workspaceMode='story',modeProject='',lastPlanCount=0,masterKey='',renderedMode='';
function setWorkspaceMode(mode){workspaceMode=mode;render();}
function renderWorkspace(){
 const id=project?.id||'new',count=project?.scenes.length||0;
 if(modeProject!==id){modeProject=id;workspaceMode=project?.export?'review':count?(project.scenes.some(s=>s.image)?'cuts':'plan'):'story';lastPlanCount=count;}
 if(!lastPlanCount&&count&&workspaceMode==='story')workspaceMode='plan';lastPlanCount=count;
 if(renderedMode!==workspaceMode){document.querySelectorAll('video,audio').forEach(m=>m.pause());renderedMode=workspaceMode;}
 document.body.setAttribute('data-work-mode',workspaceMode);
 $('master-review').hidden=workspaceMode!=='review';
 const file=project?.export?.video;
 $('master-review-note').textContent=file?`${project.export.isDraft?'자동 제작 초안 · 사람 검토 필요':'편집 영상'} · ${Number(project.export.duration).toFixed(2)}초. 아래 컷 번호를 누르면 해당 개별 영상으로 돌아갑니다. ${project.export.repairSummary||''}`:'전체 편집본이 아직 없습니다. 개별 컷의 영상과 음성을 준비한 뒤 연결하세요.';
 const key=project?.id+':'+file;if(key!==masterKey){masterKey=key;$('master-player').innerHTML=file?`<video controls playsinline preload="metadata" aria-label="전체 편집본 검토" src="${url(file)}"></video><a href="${url(file)}" download>전체 영상 다운로드 ↗</a>`:'<p class="hint">컷 제작 단계에서 영상·음성 준비 상태를 확인할 수 있습니다.</p>';}
 $('master-cut-links').innerHTML=(project?.scenes||[]).map((s,i)=>`<button class="button secondary compact" data-review-cut="${esc(s.id)}">${String(i+1).padStart(2,'0')} ${esc(s.title)}</button>`).join('');
 if(workspaceMode==='plan'&&count)$('shooting-plan').open=true;
 const current={story:1,plan:2,cuts:3,review:4}[workspaceMode];document.querySelectorAll('[data-step]').forEach(el=>el.classList.toggle('active',Number(el.dataset.step)===current));
}
function render(){
 if($('shot-repair-dialog')?.open)renderShotRepair();
 renderEpisodes();
 renderSeriesBible();
 $('lock-current').hidden=!project?.protected;$('lock-current').textContent='전체 다시 잠그기';
 renderVoiceCandidates();
  const s=scene(), working=busy(), shotWorking=sceneBusy(), ro=readOnly();
  $('preview').classList.toggle('is-portrait',project?.aspectRatio==='9:16');
  $('add-actor').disabled=!project||working||ro;
  $('produce-film').disabled=!project?.scenes.length||working||ro;
  if($('cast-details').dataset.project!==(project?.id||'')){$('cast-details').open=!!project?.actors.some(a=>!a.portrait);$('cast-details').dataset.project=project?.id||'';}
  const storyState=(project?.id||'new')+':'+!!project?.scenes.length;
  if($('story-settings').dataset.state!==storyState){$('story-settings').open=!project?.scenes.length;$('story-settings').dataset.state=storyState;}
  document.body.classList.toggle('has-scenes',!!project?.scenes.length);
  $('project-title').textContent=project?.title||'이야기가 장면이 되는 곳';
  $('edit-project').disabled=!project||ro;
  $('professional-replan').hidden=!project?.scenes.length||ro||!health?.cinematographyVersion;$('professional-replan').disabled=working;
  $('edit-story').hidden=!project||ro;$('previous-story').hidden=!project?.parentProjectId;
  $('edit-project').setAttribute('aria-label',project?`${project.title} · 제목과 소개 수정`:'프로젝트를 먼저 선택하세요');
  $('edit-project').title=project?.description||'프로젝트 제목·소개 수정';
  $('connection-text').textContent=health?.ready?'생성 서버 연결됨':'모델 준비 중';
  $('footer-status').textContent=working?(activeJobs().every(j=>j.kind==='world_proposal')?'Bedrock에서 세계관 변경안을 정리하고 있습니다.':'GPU에서 장면을 만들고 있습니다. 페이지를 닫아도 작업은 이어집니다.'):'AWS 서울 · 독립 GPU 워커';
  const stage=project?.export?4:project?.scenes.some(x=>x.video)?3:project?.scenes.some(x=>x.image)||project?.status==='imaging'?2:1;
  document.querySelectorAll('[data-step]').forEach(el=>{el.classList.toggle('active',+el.dataset.step===stage);el.classList.toggle('done',+el.dataset.step<stage);});
  const plannerOptions=health?.bedrockPlanners||{};const plannerKey=JSON.stringify(plannerOptions)+':'+!!project?.seriesBibleView?.revision;
  if(plannerKey!==plannerOptionsKey){plannerOptionsKey=plannerKey;$('planner-model').innerHTML='<option value="planner38">Qwen · 자체 GPU</option>'+Object.entries(plannerOptions).map(([key,m])=>`<option value="${esc(key)}">${esc(m.repo)} · Bedrock${m.recommended?' · 추천':''}</option>`).join('');$('planner-model').value=plannerChoice||(project?.seriesBibleView?.revision&&plannerOptions.bedrock_opus46?'bedrock_opus46':Object.entries(plannerOptions).find(([k,m])=>m.recommended)?.[0]||'planner38');}
  $('planner-model').disabled=working||ro;$('story-mode').disabled=working||ro||!health?.storyModesSupport;
  $('expand').disabled=working||!!(project?.castLocked&&!((project?.episodeContext||project?.seriesBible)&&!project?.scenes.length))||!health?.ready;
  $('expand').textContent=ro?'새 이야기로 시작하기':'✦ 시나리오 확장';
  if(ro)$('expand').disabled=false;
  $('scenario').disabled=working||!!(project?.castLocked&&!((project?.episodeContext||project?.seriesBible)&&!project?.scenes.length));
  $('genre').disabled=working||!!(project?.castLocked&&!((project?.episodeContext||project?.seriesBible)&&!project?.scenes.length));
  $('storyboard').disabled=working||ro||!project?.scenes.length||!health?.ready||project.actors.some(a=>!a.portrait);
  $('storyboard').textContent=project?.castLocked?'누락된 장면 생성':'배우 확정 · 장면 생성';
  $('voices').disabled=working||ro||!project?.actors.length;
  const speakers=project?.actors.filter(canSpeak)||[];
  const hasVoices=!!speakers.length&&speakers.every(a=>a.voiceReference);
  $('voices').textContent=hasVoices?'✓ 배우 목소리 고정됨':'♫ 배우 목소리 만들기';
  if(hasVoices||!speakers.length)$('voices').disabled=true;
  $('cast-lock').textContent=project?.castLocked?'⌑ 참조 고정':'배우 기준 이미지';
  $('cast-lock').className=`badge ${project?.castLocked?'lavender':''}`;
  if(project?.synopsis){$('synopsis').innerHTML=`<span class="small-label">${project.editorialReview?'확장·편집한 이야기':'AI가 확장한 이야기'}</span><p>${esc(project.synopsis)}</p>${project.storyWarnings?.length?`<p class="form-error">검토 필요: ${project.storyWarnings.map(w=>esc(project.plannerAudit?.timingAdjustment&&/editDuration.*합계/.test(w)?'모델 원안의 시간 배분(조정 전): '+w:w)).join('<br>')}</p>`:''}${ro?'<p class="read-only-note">완성 예제를 보고 있습니다. 새 이야기로 직접 만들어 보세요.</p>':''}`;}else{$('synopsis').innerHTML=emptySynopsis;}
  const job=currentJob();renderQueue();renderSceneCandidates();
  const next=nextStep();$('next-step').hidden=!next;
  if(next){$('next-title').textContent=next.title;$('next-note').textContent=next.note;$('next-action').textContent=next.button;$('next-action').disabled=working||!health?.ready;}
  $('job-status').hidden=!job;
  if(job){const message=job.state==='done'?`${jobNames[job.kind]||'해당 단계'} 완료${job.kind==='plan'?' · 이미지 생성 전':job.kind==='storyboard'?' · 영상 생성 전':''}`:job.message;$('job-status').className=`job-status ${job.state==='failed'?'failed':''}`;$('job-status').innerHTML=`<div class="job-top"><span>${esc(message)}</span><span>${job.state==='done'?'단계 완료':job.state==='failed'?'실패':Math.round((job.progress||0)*100)+'%'}</span></div>${['running','queued'].includes(job.state)?`<div class="progress"><i style="width:${Math.max(3,(job.progress||0)*100)}%"></i></div><div class="job-note">실제 모델 생성은 수 분 이상 걸릴 수 있습니다.</div>`:job.seconds?`<div class="job-note">이번 작업 ${Math.round(job.seconds)}초</div>`:''}`;}
  if(project?.actors.length){const markup=project.actors.map(a=>`<div class="actor">${a.portrait?`<img class="actor-photo" src="${url(a.portrait)}" alt="${esc(a.name)} 배우 기준 이미지"><span class="lock-overlay">${project.castLocked?'⌑ 고정':'기준 사진'}</span>`:'<div class="actor-placeholder"><span>◈</span><small>배우 생성 대기</small></div>'}<div class="actor-name"><strong>${esc(a.name)}</strong><button data-upload="${a.id}" ${working||ro?'disabled':''}>사진 교체</button></div><label class="actor-role-label">역할<select data-actor-role="${a.id}" ${working||ro?'disabled':''}><option value="lead" ${(a.role||(a===project.actors[0]?'lead':'supporting'))==='lead'?'selected':''}>주연</option><option value="supporting" ${a.role==='supporting'||(!a.role&&a!==project.actors[0])?'selected':''}>조연</option></select></label><p class="actor-description">${esc(a.description)}</p><button class="button secondary full" data-character="${a.id}" ${ro?'disabled':''}>✦ 후보 만들기 · 선택${a.candidates?.length?' ('+a.candidates.length+')':''}</button><button class="button secondary full" data-voice-candidates="${esc(a.id)}" ${ro||!canSpeak(a)?'disabled':''}>목소리 후보 만들기·선택</button>${a.voiceReference?`<span class="actor-voice-label">⌑ 고정된 배우 목소리</span><audio controls preload="metadata" src="${url(a.voiceReference)}" aria-label="${esc(a.name)} 기준 목소리"></audio>`:''}<button class="voice-upload" data-voice-upload="${a.id}" ${working||ro||!canSpeak(a)?'disabled':''}>${a.voiceReference?'목소리 교체':'기준 음성 업로드'}</button></div>`).join('');if(markup!==actorMarkupKey){$('actors').innerHTML=markup;actorMarkupKey=markup;}}else{const key=project?'empty:'+project.id:'';if(actorMarkupKey!==key||project){$('actors').innerHTML=project?(project.status==='draft'?'<p class="hint">시나리오를 확장하면 등장인물과 장면이 여기에 표시됩니다.</p>':'<p class="hint">이 이야기에는 등록된 등장인물이 없습니다. 장면 배경만 생성할 수 있습니다.</p>'):emptyActors;actorMarkupKey=key;}}
  const shots=project?.scenes||[];
  $('story-structure').textContent=project?.scenes.length?`${shots.length}개 장면 · 약 ${Math.round(shots.reduce((n,x)=>n+(x.editDuration??x.duration),0))}초`:`목표 ${$('target-duration').value||60}초`;
  $('scene-count').textContent=project?.scenes.length?`${shots.length}개 장면 · ${Math.round(shots.reduce((n,x)=>n+(x.editDuration??x.duration),0))}초`:'시나리오를 확장해 장면을 구성하세요';
  $('shot-list').innerHTML=shots.map((x,i)=>`<button class="shot ${x.id===selected?'active':''}" data-scene="${x.id}" aria-label="${i+1}번 장면 ${esc(x.title)}"><div class="shot-image">${x.image?`<img src="${url(x.image)}" alt="${esc(x.title)}">`:'<span>◈</span>'}<span class="shot-number">${String(i+1).padStart(2,'0')}</span><span class="shot-duration">${Math.round(x.editDuration??x.duration)}초</span></div><div class="shot-title">${esc(x.title)}</div><div class="shot-caption">${esc(shotQueueLabel(x))}</div></button>`).join('');
  document.querySelectorAll('[data-view]').forEach(el=>el.setAttribute('aria-selected',String(el.dataset.view===view)));
  $('preview-label').textContent=`SCENE ${String(shots.findIndex(x=>x.id===selected)+1).padStart(2,'0')}`;
  renderQualityStudy();
  renderShootingPlan();renderPlannerComparison();renderPreview();renderWorkspace();
  if(s){const sceneAudio=!s.video&&s.voiceAudio, speechCheck=s.dubVoiceCheck||s.voiceCheck;$('scene-description').innerHTML=`<h3>${esc(s.title)}</h3><p>${esc(s.description)}</p>${s.dialogue?`<p class="dialogue">${esc(s.dialogue)}</p>`:''}${sceneAudio?`<audio controls preload="metadata" src="${url(sceneAudio)}" aria-label="${s.dubbedVideo?'현재 컷 음성':'생성한 배우 대사'}"></audio><small class="hint">${s.dubbedVideo?'현재 컷 음성':'생성한 대사'} · ${checkLabel(speechCheck)} · 화자 cosine ${typeof speechCheck?.speakerCosine==='number'?speechCheck.speakerCosine.toFixed(3):'미측정'} · 한국어 CER ${typeof speechCheck?.normalizedKoreanCER==='number'?(speechCheck.normalizedKoreanCER*100).toFixed(1)+'%':'미측정'}</small>`:''}${project.export?`<div class="download-links"><a href="${url(project.export.video)}" download="${esc(project.title)}.mp4">완성 영상 다운로드 ↗</a><a href="${url(project.export.subtitles)}" download>한국어 자막</a><a href="${url(project.export.report)}" download>생성·배우 비교 기록</a></div>`:''}`;}
  const editorSignature=project?`${project.id}:${selected}:${s?.visualPrompt}:${s?.motionPrompt}:${s?.camera}:${s?.shotSize}:${s?.angle}:${s?.dialogue}:${s?.description}:${s?.editDuration}:${s?.generationDuration}:${s?.voiceover}:${JSON.stringify(s?.dialogueDirections)}:${s?.imageContinuity}:${s?.motionContinuity}:${s?.soundDesign}:${s?.noDialogueSoundProfile}:${s?.soundGainDb}:${s?.soundStart}:${s?.promptMode}:${s?.framingMode}:${s?.negativePrompt}:${JSON.stringify(s?.actorIds)}:${JSON.stringify(project.actors.map(a=>[a.id,a.name,a.role]))}`:'';
  const directorKey=project?`${project.id}:${selected}`:'';if(directorKey!==directorSceneKey){directorSceneKey=directorKey;$('director-request').value='';}
  if(editorSignature!==editorKey){editorKey=editorSignature;$('motion').value=s?.motionPrompt||'';$('visual').value=s?.visualPrompt||'';$('dialogue').value=s?.dialogue||'';$('camera').value=s?.camera||'push';$('shot-size').value=s?.shotSize||'';$('angle').value=s?.angle||'';
   $('generation-duration').value=s?.generationDuration??Math.min(15,Math.max(4,s?.duration??5));$('edit-duration').value=s?.editDuration??s?.duration??5;$('voiceover-mode').checked=!!s?.voiceover;
   renderLinePerformances(s);$('sound-design').value=s?.soundDesign||'';$('sound-gain').value=s?.soundGainDb??-18;$('sound-start').value=s?.soundStart??0;
   if(health?.shotContinuitySupport){$('image-continuity').value=s?.imageContinuity||'';$('motion-continuity').value=s?.motionContinuity||'';}
   if(health?.noDialogueAudioSupport)$('no-dialogue-sound').value=s?.noDialogueSoundProfile||'silence';
   $('scene-summary').value=s?.description||'';$('prompt-mode').value=s?.promptMode||'assisted';$('framing-mode').value=s?.framingMode||'controls';$('negative-prompt').value=s?.negativePrompt||'';
   $('scene-cast').innerHTML=(project?.actors||[]).map(a=>`<label><input type="checkbox" data-scene-actor="${a.id}" ${s?.actorIds?.includes(a.id)?'checked':''}>${esc(a.name)}${a.role==='lead'?' · 주연':''}</label>`).join('');
  }
  for(const id of ['motion','visual','dialogue','camera','shot-size','angle','director-request','director-suggest','scene-summary','prompt-mode','framing-mode','negative-prompt','reset-framing'])$(id).disabled=!s||working||ro;
  for(const id of ['sound-design','sound-gain','sound-start','sound-file','remove-sound'])$(id).disabled=!s||working||ro||!health?.soundtrackSupport;
  const soundKey=s?.soundTrack||'';if($('sound-preview').dataset.file!==soundKey){$('sound-preview').dataset.file=soundKey;$('sound-preview').innerHTML=soundKey?`<p>최종 편집본에 믹싱할 음원</p><audio controls preload="metadata" src="${url(soundKey)}"></audio>`:'<p class="hint">음원 미적용 · 사운드 메모만으로 효과음이 추가되지 않습니다.</p>';}
  document.querySelectorAll('[data-line-emotion],[data-line-direction]').forEach(el=>el.disabled=!s||working||ro||!health?.performanceSupport);
  $('remove-sound').hidden=!s?.soundTrack;
  if(health?.shotContinuitySupport){$('shot-state-settings').hidden=false;for(const id of ['image-continuity','motion-continuity'])$(id).disabled=!s||working||ro;}
  if(health?.noDialogueAudioSupport){$('no-dialogue-settings').hidden=!!s?.dialogue?.trim();$('no-dialogue-sound').disabled=!s||working||ro;}
  $('generation-duration').disabled=!s||working||ro;$('edit-duration').disabled=!s||working||ro||!health?.cinematographyVersion;$('voiceover-mode').disabled=!s||working||ro||!health?.cinematographyVersion;
  $('open-shooting-helper').disabled=!s;
  $('shooting-build').disabled=!s||shotWorking||ro;
  $('director-request').disabled=!s||shotWorking||ro;
  $('director-suggest').disabled=!s||shotWorking||ro;
  document.querySelectorAll('[data-scene-actor]').forEach(el=>el.disabled=!s||working||ro);
  $('manual-framing-note').textContent=Object.keys(s?.framingOverrides||{}).length?'사람 설정 유지: '+Object.entries(s.framingOverrides).map(([k,v])=>({camera:cameraLabels[v],shotSize:shotLabels[v],angle:angleLabels[v]})[k]).join(' · '):'구도·시점·카메라를 직접 변경해 저장하면 이후 AI 제안에서도 유지합니다.';
  $('inspect-image-prompt').disabled=!s||ro;$('inspect-video-prompt').disabled=!s||ro;
  $('direction-note').textContent=s?.directionNote||'자동 연출 제안으로 구도와 카메라에 의도를 더해 보세요.';
  const proposal=s?.directionProposal;
  $('direction-proposal').innerHTML=proposal?`<div class="proposal-card"><strong>연출가의 제안</strong><p>${esc(proposal.directionNote)}</p>${proposal.warnings?.length?`<p class="form-error">검토 필요: ${proposal.warnings.map(esc).join('<br>')}</p>`:''}<p>${esc(shotLabels[proposal.shotSize])} · ${esc(angleLabels[proposal.angle])} · ${esc(cameraLabels[proposal.camera])}</p><p>${esc(proposal.description)}</p><details><summary>AI 제안 프롬프트 · 최종 입력은 별도 확인</summary><p>${esc(proposal.visualPrompt)}</p><p>${esc(proposal.motionPrompt)}</p></details><p class="hint">적용하면 이 장면의 이미지·영상은 다시 생성해야 합니다. 이전 원본은 보관합니다.</p><button data-apply-direction="${proposal.id}" class="button secondary" ${working||ro?'disabled':''}>제안 적용</button><button data-apply-direction="${proposal.id}" data-render-direction="1" class="button primary" ${working||ro||!project.castLocked?'disabled':''}>적용하고 이미지 생성</button></div>`:'';
  renderCharacterDialog();
  $('save-scene').disabled=!s||working||ro;
  $('regenerate').disabled=!s||(!project?.castLocked&&(!project?.actors.every(a=>a.portrait)||shotWorking))||ro;
  $('regenerate').textContent=project?.castLocked?'▦ 이미지 후보 만들기·선택':'▷ 이 컷 이미지 만들기';
  $('scene-video').disabled=!s?.image||shotWorking||ro;
  $('scene-dub').hidden=!s?.video; $('scene-dub').disabled=!s?.video||shotWorking||ro;
  $('favorite-scene').disabled=!s?.video||working||ro;
  $('favorite-scene').textContent=s?.favorite?'★ 선택한 장면':'☆ 마음에 드는 장면';
  $('favorite-scene').setAttribute('aria-pressed',String(!!s?.favorite));
  $('scene-upscale').disabled=!s?.video||!s?.favorite||shotWorking||ro;
  $('upscale-scale').disabled=shotWorking||ro;
  $('upscale-result').innerHTML=s?.upscaledVideo?`<p class="hint">${s.upscaleMeta.sourceWidth} × ${s.upscaleMeta.sourceHeight} → ${s.upscaleMeta.width} × ${s.upscaleMeta.height} · ${checkLabel(s.upscaleCheck)}${s.upscaleMeta.decodedAudioVerified?' · 음성 원본 유지':''}</p><a href="${url(s.upscaledVideo)}" target="_blank" rel="noopener" class="text-button">고해상도 영상 열기 ↗</a><p class="hint">생성 원본은 함께 보관합니다.</p>`:'';
  const allVideos=project?.scenes.length&&project.scenes.every(x=>x.video), allDubbed=project?.scenes.length&&project.scenes.every(x=>x.dubbedVideo||(x.video&&!x.dialogue?.trim()));
  $('all-video').textContent=allDubbed?'✓ 영상·음성 파일 준비':allVideos?'♫ 전체 대사·입 모양 생성':'▷ 전체 영상 만들기';
  $('add-scene').disabled=!s||working||ro;
  const position=project?.scenes.findIndex(x=>x.id===selected)??-1;
  const previous=position>0?project.scenes[position-1]:null;
  $('continue-scene').disabled=!previous?.video||working||ro;
  $('continue-scene').textContent=s?.continuity?'↳ 이전 장면에서 다시 이어받기':'↳ 이전 장면의 마지막 프레임 이어받기';
  $('continuity-note').textContent=s?.continuityStale?'이전 영상이 바뀌었습니다. 다시 이어받은 뒤 영상을 생성하세요.':s?.continuity?'이전 영상의 마지막 프레임을 키프레임으로 사용 중입니다. Kandinsky는 시작 이미지, FastH3·H3는 장면 참조로 사용합니다.':previous?.video?'이전 영상의 마지막 프레임으로 현재 키프레임을 교체합니다. 현재 장면의 영상·음성은 다시 생성합니다.':previous?'이전 장면의 영상을 먼저 생성하면 이어받을 수 있습니다.':'첫 장면은 자체 이미지에서 시작합니다.';
  $('all-video').disabled=!project?.scenes.length||project.scenes.some(x=>!x.image)||working||ro||allDubbed;
  $('export').disabled=!allDubbed||working;
  if(project?.export)$('export').disabled=false;
  $('duration').textContent=s?`${s.duration.toFixed(1)}초`:'약 5초';
  if(!routeInitialized&&health?.selection){$('generation-route').value='auto';routeInitialized=true;}
  const fast=['fasth3','singularity_v2'].includes($('generation-route').value), native=$('generation-route').value==='minimax_h3';
  const fastOption=Array.from($('generation-route').options).find(o=>o.value==='fasth3');
  const singularityOption=Array.from($('generation-route').options).find(o=>o.value==='singularity_v2');if(singularityOption)singularityOption.disabled=!health?.singularityV2?.ready;
  if(fastOption){fastOption.disabled=!health?.fastH3?.ready;fastOption.textContent=health?.fastH3?.ready?'FastH3 Omni · 8단계 영상·음성 동시 생성 (실험)':'FastH3 Omni · 속도 실측 준비 중';}
  $('generation-route').disabled=shotWorking||ro;
  $('singularity-voice-options').hidden=$('generation-route').value!=='singularity_v2'||!s?.dialogue;
  if($('generation-route').value==='singularity_v2')$('dialogue-audio-mode').value='native';
  Array.from($('dialogue-audio-mode').options).forEach(o=>{if(o.value==='locked_clone')o.disabled=$('generation-route').value==='singularity_v2';});
  $('dialogue-audio-options').hidden=(!fast&&$('generation-route').value!=='auto')||!s?.dialogue;$('dialogue-audio-mode').disabled=shotWorking||ro;
  showRouteHelp(s?[s]:[]);
  $('route-hint').textContent=($('generation-route').value==='auto'?'FastH3로 배우·장면 참조 영상을 만들며 대사가 있으면 배우 목소리도 입력합니다. 대사 없는 배경·행동 컷은 음성 합성 없이 환경음과 함께 생성합니다. FastH3 준비 전에는 이미지→영상 경로를 선택합니다. 두 명 대화는 실험 기능이며 결과의 얼굴·화자 전환을 검토해야 합니다. 참조 영상 방식은 첫 프레임 픽셀을 고정하지 않습니다.':fast?`${$('generation-route').value==='singularity_v2'?'Singularity v2 + Turbo LoRA':'FastH3 Omni'} · 배우·장면·복제 목소리를 참조해 영상과 음성을 함께 만듭니다. 첫 프레임은 고정하지 않습니다. ${health?.fastH3?.timingLabel||'현재 서버에서 속도를 실측 중입니다.'} 캐릭터 외형·한국어 대사·목소리는 생성 후 비교하세요.`:native?'H3 원본 · 배우·장면·음성을 참조하는 Comfy INT8 20단계 경로입니다. 첫 프레임은 고정하지 않습니다. 4~15초 설정을 지원하며 새 실행 경로의 품질·속도를 실측 중입니다.':'Kandinsky 6 · 장면 이미지로 영상을 만든 뒤 배우 목소리와 입 모양을 붙입니다. 무음 영상 생성 실측은 약 12분입니다.')+(project?.actors.some(a=>!isHuman(a))?' 만화 캐릭터도 대사를 생성할 수 있습니다. 외형·입 모양은 직접 검토해야 합니다.':'');
  $('mode').disabled=true;
  $('mode').options[0].textContent=native?'표준 · 장면 설정 길이 / 480p':fast?'표준 · 장면 설정 길이 / 480p':'표준 · 약 5초 / 480p';
  $('mode').options[1].disabled=true;
  $('mode').value='quality';
  const dimensions=s?.videoMeta?`${s.videoMeta.width} × ${s.videoMeta.height}`:native?'864 × 480':'864 × 480';
  $('video-resolution').textContent=`${project?.aspectRatio==='9:16'?'세로':'가로'} · ${dimensions}`;
  const scannedFrames=(s?.dubCheck||s?.videoCheck)?.sequence?.scannedFrames;
  const status=s?.dubbedVideo?checkLabel(s.dubCheck):s?.video?checkLabel(s.videoCheck):s?.image?checkLabel(s.imageCheck):'시나리오 구성';
  $('scene-state').textContent=status;$('scene-state').className=`badge ${s?.image?checkClass(s.dubbedVideo?s.dubCheck:s.video?s.videoCheck:s.imageCheck):''}`;
  $('identity-card').innerHTML=`<div class="identity-title"><span>⌁ 배우 일관성</span><span class="badge ${s?.image?checkClass(s.dubbedVideo?s.dubCheck:s.video?s.videoCheck:s.imageCheck):'lavender'}">${s?.image?esc(status):'참조 기반'}</span></div><p>${s?.imageCheck?.characterReview?.length?'비인간 캐릭터는 기준 이미지의 색·형태·눈·재질을 직접 비교해야 합니다. 얼굴 점수는 사람 배우에만 적용됩니다.':scannedFrames?`전체 ${scannedFrames}프레임의 얼굴을 기준 사진과 비교했습니다. 비교 화면에는 대표 3장을 표시합니다.`:s?.video?'영상의 시작·중간·끝 프레임을 배우 기준 사진과 비교했습니다.':s?.image?'이 장면은 고정한 배우 사진을 직접 참조해 생성했습니다.':'배우 기준 이미지를 장면에 적용하고, 영상의 시작·중간·끝 얼굴을 비교합니다.'}</p><button id="open-check" class="text-button">비교 화면 열기 →</button><small>얼굴 유사도는 참고값이며, 동일성을 보장하지 않습니다.</small>`;
  $('timeline-clips').innerHTML=shots.map((x,i)=>`<button class="clip ${x.id===selected?'active':''}" data-scene="${x.id}" aria-label="타임라인 ${i+1}번 장면">${x.image?`<img src="${url(x.image)}" alt="">`:''}<span class="clip-overlay"><span>${String(i+1).padStart(2,'0')}</span><span>${Math.round(x.editDuration??x.duration)}초 ${x.video?'▷':''}</span></span><span class="clip-title">${esc(x.title)}</span></button>`).join('');
  $('timeline-status').textContent=project?.scenes.length?`${project.scenes.filter(x=>x.video&&(!x.dialogue?.trim()||x.dubbedVideo)).length}/${project.scenes.length} 장면 영상·음성 준비 · 립싱크 별도 검토`:'장면을 완성해 이야기를 이어보세요';
  $('subtitle-track').textContent=project?.scenes.map(x=>x.dialogue).filter(Boolean).join('　 / 　')||'장면마다 작성한 대사가 최종 영상의 자막으로 연결됩니다.';
  const total=Math.round(shots.reduce((n,x)=>n+(x.editDuration??x.duration),0));$('time-total').textContent=`00:00 / ${clockTime(total)}`;
  let offset=0;$('timeline-ruler').innerHTML=[0,...shots.map(x=>offset+=(x.editDuration??x.duration))].map(n=>`<span>${Math.round(n)}초</span>`).join('');
  $('shot-list').style.setProperty('--scene-count',shots.length);$('timeline-clips').style.setProperty('--scene-count',shots.length);
  $('model-settings').innerHTML=Object.entries({...health?.models,...(project?.planner?{planner:project.planner}:{}),...(project?.actors[0]?.portraitModel?{portrait:project.actors[0].portraitModel}:{}),...(s?.imageMeta?.model?{image:s.imageMeta.model}:{}),...(s?.videoMeta?.model?{video:s.videoMeta.model}:{}),...(s?.voiceMeta?.model?{voice:s.voiceMeta.model}:{}),...(s?.dubMeta?.model?{lipsync:s.dubMeta.model}:{}),...(s?.upscaleMeta?.model?{upscale:s.upscaleMeta.model}:{})}).map(([role,m])=>`<div class="model-row"><small>${esc({planner:'STORY',portrait:'CAST',image:'FRAME',video:'FILM',voice:'VOICE',lipsync:'LIP SYNC',upscale:'UPSCALE'}[role])}</small><p>${esc(m.repo)}</p><a href="${esc(m.documentation||'https://huggingface.co/'+encodeURI(m.repo))}" target="_blank" rel="noreferrer">${esc(m.license)} · 모델 정보 ↗</a></div>`).join('')+'<p class="hint">이미지·영상·음성의 실제 모델과 외부 기준 이미지 출처는 각 결과 기록을 따릅니다. 시나리오 기획은 선택에 따라 Bedrock 유료 API를 사용합니다. 고정한 모델 버전과 참조 기록은 내보내기 보고서에 포함됩니다.</p>';
}

let qualityMarkup='';
function renderQualityStudy(){
 const study=project?.qualityStudy||project?.longShotComparison;$('quality-study').hidden=!study;if(!study)return;
 const rows=(study.cases||[]).map(c=>({...c,status:c.status||(c.video?'generated':'running')})),generated=rows.filter(c=>c.status==='generated').length,failed=rows.filter(c=>c.status==='failed').length;
 const access=(study.modelAccess||[]).filter(c=>c.status==='access_blocked').map(c=>c.repo+' · 접근 승인 필요');
 const pending=Object.entries(study.modelDownloads||{}).filter(([,state])=>state==='downloading').map(([repo])=>repo+' · 가중치 준비 중');
 $('quality-study-status').textContent=`원본 생성 ${generated}건 · 실패 ${failed}건${[...pending,...access].length?' · '+[...pending,...access].join(' / '):''}`;
 const markup=rows.map(c=>{const face=c.faceCheck?.sequence?.minimumCosine??Math.min(...(c.faceCheck?.actors||[]).map(a=>a.cosine).filter(Number.isFinite));const cer=c.wholeNormalizedKoreanCER??c.voiceCheck?.wholeNormalizedKoreanCER??c.voiceCheck?.normalizedKoreanCER;const file=c.video||c.audio||c.image;return `<article class="quality-result"><div><strong>${esc(c.repo||c.modelKey)}</strong><small>${esc(project.scenes.find(s=>s.id===c.sceneId)?.title||c.sceneId)} · ${esc(c.kind||'video')} · ${c.status==='generated'?'원본 생성됨':c.status==='failed'?'실패':'실행 중'}${c.reusedOriginal?' · 기존 실측 재사용':''}</small></div><p>${Number.isFinite(face)?'얼굴 최소 cosine '+face.toFixed(3):'얼굴 비교 —'} · ${typeof cer==='number'?'대사 오류율 '+(cer*100).toFixed(1)+'%':'대사 비교 —'}</p>${(c.metadata?.totalSeconds??c.videoMeta?.totalSeconds)!=null?`<p>생성 ${(c.metadata?.totalSeconds??c.videoMeta?.totalSeconds).toFixed(1)}초 · ${c.metadata?.frames??c.videoMeta?.frames??'—'}프레임 · ${c.metadata?.steps??c.videoMeta?.steps??'—'}단계</p>`:''}${c.review?.character?`<p>${esc(c.review.character)}<br>${esc(c.review.lipSync||'입 모양은 별도 검토')}</p>`:''}${c.error?`<p class="form-error">${esc(c.error)}</p>`:''}${file?`<a href="${url(file)}" target="_blank" rel="noopener">생성 원본 열기 ↗</a>`:''}</article>`;}).join('')||'<p class="hint">비교 작업이 실행되면 결과가 여기에 쌓입니다.</p>';
 if(markup!==qualityMarkup){$('quality-study-results').innerHTML=markup;qualityMarkup=markup;}
}

let previewKey='', actorMarkupKey='', clipVersion='final';
let shootingMarkup='';
function renderShootingPlan(){
 const shots=project?.scenes||[];const panel=$('shooting-plan');panel.hidden=!shots.length;
 if(!shots.length)return;
 const state=project.id+':'+shots.some(s=>s.image);if(panel.dataset.state!==state){panel.open=!shots.some(s=>s.image);panel.dataset.state=state;}
 const purposes={establishing:'공간 도입',action:'행동',insert:'단서·소품',dialogue:'대화',reaction:'반응',reveal:'정보 공개',transition:'전환'};
 const signature=JSON.stringify([project.id,project.actors,activeJobs(),shots.map(s=>[s.id,s.title,s.editDuration,s.duration,s.shotPurpose,s.dramaticBeat,s.description,s.shotSize,s.angle,s.camera,s.dialogue,s.dialogueDirections,s.voiceover,s.soundDesign,s.soundTrack,s.soundGainDb,s.soundStart,s.continuityNote,s.continuityNotes,s.imageContinuity,s.motionContinuity,s.directionNote,s.actorIds])]);
 if(signature!==shootingMarkup){
  shootingMarkup=signature;let offset=0;
  $('cast-proposals').innerHTML=project.actors.map(a=>`<article class="cast-proposal">${a.portrait?`<img src="${url(a.portrait)}" alt="${esc(a.name)} 선택된 배우 사진">`:""}<strong>${esc(a.name)} · ${a.role==='lead'?'주연':'조연'}</strong><p>${esc(a.description)}</p><p>목소리 제안: ${esc(a.voiceDirection||(/[가-힣]/.test(a.voiceDescription||'')?a.voiceDescription:a.dialect)||'기준 목소리를 들어 보고 음색과 연기를 선택하세요.')}${a.dialect?' / '+esc(a.dialect):''}</p><p>${activeJobs().filter(j=>j.target===a.id).map(j=>esc((jobNames[j.kind]||j.kind)+' · '+(j.message||j.state))).join('<br>')}</p><p>${a.portrait?'기준 사진 선택됨':'외형 후보 생성 전'} · ${a.voiceReference?'기준 음성 선택됨':'목소리 생성 전'}</p><button class="button secondary compact" data-character="${esc(a.id)}">배우 이미지 후보 선택</button><button class="button secondary compact" data-voice-candidates="${esc(a.id)}">목소리 후보 선택</button></article>`).join('');
  $('shooting-plan-rows').innerHTML=shots.map((s,i)=>{const start=offset;offset+=s.editDuration??s.duration;const cast=(s.actorIds||[]).map(id=>project.actors.find(a=>a.id===id)?.name||id).join(', ');
   return `<tr><td>${start.toFixed(2)}–${offset.toFixed(2)}초<br>${(s.editDuration??s.duration).toFixed(2)}초</td><td><strong>${i+1}. ${esc(s.title)}</strong><br>${esc(purposes[s.shotPurpose]||'연출 목적 미기록')}<br>${esc(s.dramaticBeat||'')}<br>화면: ${esc(cast||'인물 없는 배경')}</td><td>${esc(s.description)}</td><td>${esc(shotLabels[s.shotSize]||s.shotSize||'미정')} / ${esc(angleLabels[s.angle]||s.angle||'미정')}<br>${esc(cameraLabels[s.camera]||s.camera||'미정')}</td><td>${esc(s.dialogue||'대사 없음')}<br>${(s.dialogueDirections||[]).map(x=>`<p class="line-direction">연기: ${esc(emotionLabels[x.emotion]||x.emotion)} · ${esc(x.direction)}</p>`).join('')}<small>${s.voiceover?'무전·화면 밖 음성 / 보이는 입은 닫힘':s.dialogue?'화면 속 발화':'환경음·반응 계획'}</small></td><td>${esc(s.soundDesign||'사운드 연출 미기록')}<br><small>${s.soundTrack?'음원 적용 · 최종 편집 시 믹싱':'음원 미적용'}</small></td><td>${esc(s.imageContinuity?'이미지 시작: '+s.imageContinuity:s.continuityNotes||s.continuityNote||s.directionNote||'추가 기획 필요')}${s.motionContinuity?'<br>동작·끝 상태: '+esc(s.motionContinuity):''}</td><td><button class="button secondary compact" data-edit-shot="${esc(s.id)}">이 샷 수정</button></td></tr>`;}).join('');
  $('shooting-plan-note').textContent=`${shots.length}개 샷 · 편집 ${offset.toFixed(2)}초 / 목표 ${project.targetDuration||20}초. 환경음·음악·J/L컷은 기획 의도이며 실제 적용 여부를 따로 확인하세요.`;
 }
 $('produce-from-plan').disabled=busy()||readOnly();
}
function renderPreview(){
 const s=scene();const key=`${project?.id}:${selected}:${!!s}:${s?.status}:${view}:${s?.image}:${s?.video}:${s?.dubbedVideo}:${project?.export?.video}:${clipVersion}`;
 if(key===previewKey)return;previewKey=key;
  $('clip-inspector').hidden=view!=='video'||!s?.video;$('media-error').hidden=true;
  if(!s){$('preview').innerHTML=emptyPreview;$('scene-description').innerHTML=emptyDescription;return;}
 if(view==='image'){$('preview').innerHTML=s.image?`<img src="${url(s.image)}" alt="${esc(s.title)} 키프레임"><span class="generated-mark">AI GENERATED / KEYFRAME</span>`:`<div class="media-message"><strong>${s.status==='imaging'?'이 장면의 이미지를 생성하고 있습니다.':'시나리오가 준비되었습니다.'}</strong>${s.status==='imaging'?'완성되면 여기에 이미지가 나타납니다.':'아래 ‘이 컷 이미지 만들기’에서 시작하세요. 배우 사진이 없으면 ‘기획·배우’에서 먼저 선택하세요.'}</div>`;}
 if(view==='video'){
  const name=clipVersion==='native'?s.video:(s.dubbedVideo||s.video);
  $('preview').innerHTML=s.video?`<video controls playsinline preload="metadata" aria-label="${esc(s.title)} 개별 컷 ${clipVersion==='native'?'모델 원본':'현재 선택본'}" poster="${url(s.image)}" src="${url(name)}"></video>`:'<div class="media-message"><strong>장면에 움직임을 더하세요.</strong>이미지가 준비되면 ‘이 장면 영상 만들기’를 누르세요.</div>';
  $('clip-source').value=clipVersion;
  $('clip-source').options[0].textContent=s.dubMeta?.audioMode==='speech_free_ambience'?'현재 컷 · 환경음만':'현재 컷 · 선택된 음성';
  $('clip-links').innerHTML=s.video?`<a href="${url(name)}" target="_blank" rel="noopener">이 컷만 새 창에서 재생 ↗</a><a href="${url(name)}" download>이 컷 다운로드</a>`:'';
  $('clip-warning').textContent=s.dubMeta?.audioMode==='speech_free_ambience'?(clipVersion==='native'?'모델 원본입니다. 무대사 지시를 어긴 발화가 포함될 수 있습니다. 현재 컷은 원본 음성을 제외하고 환경음만 사용합니다.':'무대사 컷입니다. 모델 원본 음성을 제외하고 환경음만 사용합니다. 입 모양·추가 인물은 별도 검토가 필요합니다.'):s.dubMeta?.audioMode==='locked_clone'?'고정 음성으로 오디오만 교체한 컷입니다. 원본의 반복 발화·입 모양과 맞는지는 별도 검토가 필요합니다.':'대사·화자 검사와 실제 입 모양 일치는 별개입니다. 모델 원본과 현재 컷을 비교해 주세요.';
  const native=s.videoMeta?.nativeVoiceCheck||{}, final=s.dubVoiceCheck||{};
  $('clip-audit').innerHTML=`<p>작성 대사: ${esc(s.dialogue||'없음')}</p><p>모델 원본 인식: ${esc(native.wholeTranscript||native.transcript||'미검사')}</p><p>현재 음성 인식: ${esc(final.wholeTranscript||final.transcript||'미검사')}</p><p>음성을 교체해도 영상 속 입 모양은 바뀌지 않습니다.</p>`;
  const player=$('preview').querySelector('video');if(player)player.addEventListener('error',()=>{$('media-error').hidden=false;$('media-error').textContent='개별 컷을 불러오지 못했습니다. 새 창 재생으로 확인하거나 새로고침해 주세요. 미디어 오류 '+(player.error?.code||'알 수 없음');});
 }
 if(view==='check'){
  const cast=project.actors.filter(a=>s.actorIds?.includes(a.id));const check=s.dubbedVideo?s.dubCheck:s.video?s.videoCheck:s.imageCheck;
  const scoreText=x=>x.cosine===null?'얼굴 미검출':Number(x.cosine).toFixed(3);
  $('preview').innerHTML=`<div class="comparison"><h3>배우 기준 → 장면 → 영상</h3><p>배우가 같은 사람으로 보이는지 직접 확인하세요. 숫자는 얼굴 특징의 코사인 유사도이며 확률이나 정확도가 아닙니다.</p><div class="compare-cast">${cast.map(a=>`<div class="compare-person">${a.portrait?`<img src="${url(a.portrait)}" alt="${esc(a.name)} 기준">`:''}<span>${esc(a.name)}<br><small>기준 사진</small></span></div>`).join('')}</div>${(s.dubCheck||s.videoCheck)?.contactSheet?`<img class="compare-sheet" src="${url((s.dubCheck||s.videoCheck).contactSheet)}" alt="영상 시작·중간·끝 프레임 비교">`:s.image?`<img class="compare-sheet" src="${url(s.image)}" alt="생성 장면">`:'<p>장면 생성 후 비교할 수 있습니다.</p>'}${(s.dubCheck||s.videoCheck)?(s.dubCheck||s.videoCheck).samples.map(f=>`<div class="compare-frame">${{start:'시작',middle:'중간',end:'끝'}[f.position]} 프레임</div><div class="compare-scores">${(f.actors||[]).map(a=>`<span class="compare-score"><b>${esc(project.actors.find(x=>x.id===a.actorId)?.name)}</b>${scoreText(a)}</span>`).join('')||'<span class="compare-score">비교 불가 · 직접 확인 필요</span>'}</div>`).join(''):`<div class="compare-scores">${(check?.actors||[]).map(a=>`<span class="compare-score"><b>${esc(project.actors.find(x=>x.id===a.actorId)?.name)}</b>${scoreText(a)}</span>`).join('')}</div>`}${check?.characterReview?.length?'<p>비인간 캐릭터 외형: 직접 검토 필요 · 사람 얼굴 점수 적용 안 함</p>':''}<p>실험 기준 0.620 이상: 유사도 확인 / 미검출·기준 미달: 직접 검토 필요. ${check?.sequence?`전체 ${check.sequence.scannedFrames}프레임 검사 · 검토 필요 ${check.sequence.reviewFrames.length}프레임.`:s.video?'검사는 전체 프레임 중 3장만 샘플링합니다.':''}</p></div>`;
 }
}
async function selectProject(p){projectEpoch++;project=p;selected=p.scenes[0]?.id||'s1';editorKey='';previewKey='';$('scenario').value=p.scenario;$('genre').value=p.genre;$('target-duration').value=String(p.targetDuration||60);$('aspect-ratio').value=p.aspectRatio||'9:16';$('story-mode').value=p.storyMode||'expand';if(p.isModelTrial&&p.visualStyle==='animation3d'){$('generation-route').value='fasth3';routeInitialized=true;}else{$('generation-route').value=p.productionVideoModel||'auto';routeInitialized=true;}localStorage.setItem('sceneProject',p.readOnly?'showcase':p.id);history.replaceState(null,'',p.readOnly?'/':'/?project='+encodeURIComponent(p.id));render();}
async function refresh(){if(polling)return;polling=true;try{const previousReady=health?.ready,previousFast=JSON.stringify(health?.fastH3);health=await api('/api/health');if($('project-dialog').open||$('vault-dialog').open)applyLibrary(await api('/api/projects'));if(project&&!readOnly()){const epoch=projectEpoch;const p=await api(`/api/projects/${project.id}`);if(epoch!==projectEpoch)return;const json=JSON.stringify(p);if(json!==lastJSON||previousFast!==JSON.stringify(health?.fastH3)){lastJSON=json;project=p;render();}}else if(previousReady!==health.ready||previousFast!==JSON.stringify(health?.fastH3))render();}catch(e){$('connection-text').textContent='연결 확인 중';}finally{polling=false;}}
async function generate(kind,sceneId=''){
 if(!project||readOnly())return;
 let acceptReview=false;
 const targets=sceneId?[scene()]:project.scenes;
 if(kind==='video'&&showRouteHelp(targets)){$('route-help').scrollIntoView({behavior:'smooth',block:'center'});toast('선택한 영상 방식과 장면 구성이 맞지 않습니다. 화면의 ‘영상 방식 설정으로 이동’을 누르세요.');return;}
 if(kind==='video'&&targets.some(s=>s?.image&&s?.imageCheck?.status!=='matched')){acceptReview=window.confirm('일부 장면의 인물·캐릭터 외형은 직접 비교가 필요합니다. 이미지를 확인했고, 이 장면으로 영상을 생성할까요?');if(!acceptReview)return;}
 if(kind==='dub'&&targets.some(s=>project.actors.some(a=>s.actorIds.includes(a.id)&&!isHuman(a)))){acceptReview=window.confirm('사람 화자 한 명과 비인간 캐릭터가 함께 보이는 장면을 확인해 주세요. 입 모양 모델이 실제로 선택한 얼굴도 배우 기준과 비교합니다. 이 장면으로 음성·입 모양을 생성할까요?');if(!acceptReview)return;}
 if(kind==='export'&&targets.some(s=>(s?.dubCheck||s?.videoCheck)?.status!=='matched'||s?.voiceCheck?.status!=='matched'||s?.dubVoiceCheck?.status!=='matched')){acceptReview=window.confirm('일부 장면의 배우 얼굴 또는 대사·목소리에 직접 검토가 필요합니다. 비교 화면과 음성을 확인했고, 현재 결과를 내보낼까요?');if(!acceptReview)return;}
 if(requestBusy(kind,sceneId)){toast('같은 장면 또는 프로젝트 전체 작업이 이미 실행·대기 중입니다.');return;}
 const key=project.id,token=`${key}:${kind}:${sceneId}`,payload={kind,sceneId,plannerModel:$('planner-model').value||'planner38',mode:$('mode').value,videoModel:$('generation-route').value,dialogueAudioMode:$('dialogue-audio-mode').value||'native',voiceConditioning:$('singularity-voice-conditioning').value||'dialogue',acceptReview,upscaleScale:Number($('upscale-scale').value),...(kind==='image_candidates'?{candidateCount:Number($('image-candidate-count').value)}:{})};
 submitting.set(token,{projectId:key,kind,target:sceneId,state:'submitting'});render();
 try{
  const result=await api(`/api/projects/${key}/generate`,{method:'POST',body:JSON.stringify(payload)});
  if(project?.id===key){project.jobs=project.jobs||[];if(!project.jobs.some(j=>j.id===result.jobId))project.jobs.push({id:result.jobId,kind,target:sceneId,state:'queued',message:'GPU 순서를 기다리고 있습니다.'});}
  toast(kind==='export'?'완성 영상 연결을 요청했습니다.':'생성 대기열에 추가했습니다. 다른 장면도 요청할 수 있습니다.');
 }finally{submitting.delete(token);render();}
 await refresh();
}
$('expand').onclick=attempt(async()=>{
 if(readOnly()){reset();return;}
 const text=$('scenario').value.trim();if(text.length<10){toast('시나리오를 10자 이상 입력해 주세요.');return;}
 // A new expansion is a new project, preserving earlier versions.
 const isDraft=project&&!project.scenes.length&&((project.parentProjectId&&!project.actors.length)||project.episodeContext||project.shootingContext||project.seriesBible||project.seriesId);
 const p=await api(isDraft?`/api/projects/${project.id}/scenario`:'/api/projects',{method:isDraft?'PATCH':'POST',body:JSON.stringify({scenario:text,genre:$('genre').value,storyMode:$('story-mode').value||'expand',targetDuration:Number($('target-duration').value)||60,aspectRatio:$('aspect-ratio').value==='16:9'?'16:9':'9:16'})});await selectProject(p);await generate('plan');
});
$('storyboard').onclick=attempt(()=>generate('storyboard'));
$('next-action').onclick=attempt(async()=>{const step=nextStep();if(!step)return;if(step.kind==='export'){$('export').click();return;}await generate(step.kind);if(step.kind==='video'){view='video';previewKey='';render();}});
$('add-scene').onclick=()=>{
 const s=scene();if(!s)return;addingAfter=s.id;
 $('add-scene-context').textContent=`‘${s.title}’ 바로 뒤에 약 5초 장면을 추가합니다.`;
 $('add-scene-title').value='새로운 장면';$('add-scene-description').value='';$('add-scene-dialogue').value='';
 $('add-scene-continuation').disabled=!s.video||s.continuityStale;$('add-scene-continuation').checked=!!s.video&&!s.continuityStale;
 $('add-scene-hint').textContent=s.video?'이어가기를 선택하면 마지막 프레임이 즉시 준비됩니다. Kandinsky는 시작 이미지로, FastH3·H3는 연결 참조로 사용하며 정확히 같은 첫 프레임을 보장하지 않습니다.':'아직 영상이 없어 독립 장면으로 추가합니다. 이미지를 생성하거나 나중에 이전 장면을 이어받을 수 있습니다.';
 $('add-scene-error').hidden=true;$('add-scene-dialog').showModal();$('add-scene-description').focus();
};
$('close-add-scene').onclick=()=>$('add-scene-dialog').close();
$('add-scene-form').onsubmit=async e=>{
 e.preventDefault();const key=project.id,after=addingAfter;
 $('save-add-scene').disabled=true;$('save-add-scene').textContent='장면 준비 중…';$('add-scene-error').hidden=true;
 try{
  const p=await api(`/api/projects/${key}/scenes`,{method:'POST',body:JSON.stringify({afterSceneId:after,title:$('add-scene-title').value.trim(),description:$('add-scene-description').value.trim(),dialogue:$('add-scene-dialogue').value.trim(),continuePrevious:$('add-scene-continuation').checked})});
  if(project?.id===key){projectEpoch++;project=p;selected=p.addedSceneId;editorKey='';previewKey='';view='image';render();}
  $('add-scene-dialog').close();toast('장면을 추가했습니다. 연출과 대사를 확인한 뒤 영상을 만드세요.');
 }catch(error){$('add-scene-error').textContent=error.message;$('add-scene-error').hidden=false;}
 finally{$('save-add-scene').disabled=false;$('save-add-scene').textContent='장면 추가하기';}
};
$('continue-scene').onclick=attempt(async()=>{
 if(scene()?.video&&!window.confirm('현재 장면의 키프레임을 이전 영상의 마지막 프레임으로 바꿉니다. 현재 장면의 영상·음성은 다시 생성해야 합니다. 적용할까요?'))return;
 const key=project.id,id=selected;$('continue-scene').disabled=true;
 try{const p=await api(`/api/projects/${key}/scenes/${id}/continue`,{method:'POST'});if(project?.id===key){projectEpoch++;project=p;previewKey='';view='image';render();}toast('마지막 프레임을 이어받았습니다. 움직임과 대사를 확인하고 영상을 생성하세요.');}
 finally{render();}
});
$('scene-video').onclick=attempt(async()=>{await generate('video',selected);view='video';previewKey='';render();});
$('all-video').onclick=attempt(()=>generate(project?.scenes.every(s=>s.video)?'dub':'video'));
$('voices').onclick=attempt(()=>generate('voices'));
$('scene-dub').onclick=attempt(async()=>{await generate('dub',selected);view='video';previewKey='';render();});
$('regenerate').onclick=attempt(async()=>{
 await saveSceneDraft();if(!project.castLocked){await generate('image',selected);return;}candidateScene=selected;sceneCandidateKey='';$('scene-candidate-dialog').showModal();renderSceneCandidates();
});
$('close-scene-candidates').onclick=()=>$('scene-candidate-dialog').close();
$('generate-scene-candidates').onclick=attempt(()=>generate('image_candidates',candidateScene));
function renderSceneCandidates(){
 if(!$('scene-candidate-dialog').open||!candidateScene)return;
 const s=project?.scenes.find(s=>s.id===candidateScene);if(!s)return;
 $('scene-candidate-title').textContent=`${s.title} · 이미지 후보`;
 const working=sceneBusy(candidateScene),ro=readOnly(),allBusy=busy();
 $('generate-scene-candidates').disabled=working||ro;$('image-candidate-count').disabled=working||ro;
 const job=activeJobs().find(j=>j.target===candidateScene);
 $('scene-candidate-progress').textContent=job?`${job.state==='running'?'생성 중':'대기 중'} · ${job.message||'후보를 준비합니다.'}`:allBusy?'다른 작업이 끝나면 후보를 적용할 수 있습니다.':'‘이 이미지 사용’을 누르면 바로 적용합니다. 기존 결과는 이전 버전으로 보관되며, 새 이미지의 영상·음성은 다시 생성합니다.';
 const records=s.imageCandidates||[];
 const signature=JSON.stringify([project.id,s.image,records,allBusy,ro]);if(signature===sceneCandidateKey)return;sceneCandidateKey=signature;
 const current=s.image&&!records.some(c=>c.image===s.image)?`<article class="scene-candidate selected"><img src="${url(s.image)}" alt="현재 장면 이미지"><strong>현재 사용 중</strong><small>seed ${esc(s.imageMeta?.seed??s.seed)}</small></article>`:'';
 $('scene-candidate-grid').innerHTML=current+records.slice().reverse().map((c,i)=>`<article class="scene-candidate ${c.image===s.image?'selected':''}"><a href="${url(c.image)}" target="_blank" rel="noopener" aria-label="후보 원본 크게 보기"><img src="${url(c.image)}" alt="${esc(s.title)} 이미지 후보 ${records.length-i}"></a><strong>후보 ${records.length-i}${c.image===s.image?' · 현재 사용 중':''}</strong><small>seed ${esc(c.seed)} · ${esc(checkLabel(c.imageCheck))}</small><button class="button ${c.image===s.image?'secondary':'primary'} full" data-select-scene-image="${esc(c.id)}" ${allBusy||ro||c.selectable===false||c.image===s.image?'disabled':''}>${c.selectable===false?'설정 변경됨 · 새 후보 필요':c.image===s.image?'✓ 사용 중':'이 이미지 사용'}</button></article>`).join('')||'<p class="hint">아직 후보가 없습니다. 새 후보를 만들어 비교하세요.</p>';
}

$('generation-route').onchange=()=>render();
$('open-route-settings').onclick=()=>{$('direction-tab').onclick();$('generation-route').scrollIntoView({behavior:'smooth',block:'center'});$('generation-route').focus();};
$('favorite-scene').onclick=attempt(async()=>{project=await api(`/api/projects/${project.id}/scenes/${selected}`,{method:'PATCH',body:JSON.stringify({favorite:!scene()?.favorite})});render();});
$('scene-upscale').onclick=attempt(()=>generate('upscale',selected));
$('export').onclick=attempt(async()=>{if(project?.export){setWorkspaceMode('review');return;}await generate('export');});
function sceneDraft(){
 const chosen=Array.from(document.querySelectorAll('[data-scene-actor]')).filter(el=>el.checked).map(el=>el.dataset.sceneActor);
 const previous=scene()?.actorIds||[];const ids=chosen.length===previous.length&&chosen.every(id=>previous.includes(id))?previous:chosen;
 return {camera:$('camera').value,...($('shot-size').value?{shotSize:$('shot-size').value}:{}),...($('angle').value?{angle:$('angle').value}:{}),
  description:$('scene-summary').value,actorIds:ids,
  ...(health?.performanceSupport&&JSON.stringify(performanceDraft())!==JSON.stringify(scene()?.dialogueDirections||[])?{dialogueDirections:performanceDraft()}:{}),
  ...(health?.shotContinuitySupport&&$('image-continuity').value!==(scene()?.imageContinuity||'')?{imageContinuity:$('image-continuity').value}:{}),
  ...(health?.shotContinuitySupport&&$('motion-continuity').value!==(scene()?.motionContinuity||'')?{motionContinuity:$('motion-continuity').value}:{}),
  ...(health?.noDialogueAudioSupport&&$('no-dialogue-sound').value!==(scene()?.noDialogueSoundProfile||'silence')?{noDialogueSoundProfile:$('no-dialogue-sound').value}:{}),
  ...(health?.soundtrackSupport&&$('sound-design').value!==(scene()?.soundDesign||'')?{soundDesign:$('sound-design').value}:{}),
  ...(health?.soundtrackSupport&&Number($('sound-gain').value)!==(scene()?.soundGainDb??-18)?{soundGainDb:Number($('sound-gain').value)}:{}),
  ...(health?.soundtrackSupport&&Number($('sound-start').value)!==(scene()?.soundStart??0)?{soundStart:Number($('sound-start').value)}:{}),
  ...(Number($('generation-duration').value)!==(scene()?.generationDuration??Math.min(15,Math.max(4,scene()?.duration??5)))?{generationDuration:Number($('generation-duration').value)}:{}),
  ...(Number($('edit-duration').value)>0&&Number($('edit-duration').value)!==(scene()?.editDuration??scene()?.duration)?{editDuration:Number($('edit-duration').value)}:{}),
  ...(!!$('voiceover-mode').checked!==!!scene()?.voiceover?{voiceover:!!$('voiceover-mode').checked}:{}),
  promptMode:$('prompt-mode').value,framingMode:$('framing-mode').value,negativePrompt:$('negative-prompt').value,
  motionPrompt:$('motion').value,visualPrompt:$('visual').value,dialogue:$('dialogue').value};
}
async function saveSceneDraft(){
 const draft=sceneDraft(),current=scene();
 if(Object.entries(draft).every(([k,v])=>JSON.stringify(current?.[k]??(k==='promptMode'?'assisted':k==='framingMode'?'controls':''))===JSON.stringify(v)))return;
 if(busy())throw new Error('다른 작업이 끝난 후 변경한 장면 설정을 저장해 주세요. 저장하지 않은 내용으로 AI 요청을 보내지 않습니다.');
 const p=await api(`/api/projects/${project.id}/scenes/${selected}`,{method:'PATCH',body:JSON.stringify(draft)});projectEpoch++;project=p;previewKey='';render();
}
$('save-scene').onclick=attempt(async()=>{await saveSceneDraft();toast('장면 설정을 저장했습니다. 변경한 이미지·영상은 다시 생성해 주세요.');});
$('inspect-image-prompt').onclick=attempt(async()=>{await saveSceneDraft();const result=await api(`/api/projects/${project.id}/scenes/${selected}/image-prompt`);$('image-prompt-title').textContent='최종 이미지 모델 입력';$('effective-image-prompt').value=result.prompt;$('effective-negative-prompt').value=result.negativePrompt;$('image-prompt-context').textContent=`${result.mode==='direct'?'직접 입력':'AI 해석'} · 참조 이미지 ${result.references.length}개 · ${result.framingMode==='controls'?'선택한 구도 문구 추가':'입력 구도 유지'}`;$('image-prompt-dialog').showModal();});
$('inspect-video-prompt').onclick=attempt(async()=>{await saveSceneDraft();const result=await api(`/api/projects/${project.id}/scenes/${selected}/video-prompt?route=${encodeURIComponent($('generation-route').value)}&voiceConditioning=${encodeURIComponent($('singularity-voice-conditioning').value||'dialogue')}`);$('image-prompt-title').textContent='최종 영상 모델 입력';$('effective-image-prompt').value=result.prompt;$('effective-negative-prompt').value=result.negativePrompt;$('image-prompt-context').textContent='선택 경로: '+result.route+' · 장면 이미지 지시와 행동·움직임 지시를 함께 사용합니다. '+(result.timingNote||'');$('image-prompt-dialog').showModal();});
$('close-image-prompt').onclick=()=>$('image-prompt-dialog').close();
$('reset-framing').onclick=attempt(async()=>{project=await api(`/api/projects/${project.id}/scenes/${selected}`,{method:'PATCH',body:JSON.stringify({clearFramingOverrides:true})});projectEpoch++;render();toast('AI가 새 구도를 제안할 수 있습니다.');});
$('prompt-mode').onchange=()=>{if($('prompt-mode').value==='direct')$('framing-mode').value='prompt';};
for(const id of ['camera','shot-size','angle'])$(id).onchange=()=>{$('framing-mode').value='controls';};
document.addEventListener('play',e=>{document.querySelectorAll('video,audio').forEach(m=>{if(m!==e.target)m.pause();});},true);
document.addEventListener('change',attempt(async e=>{const role=e.target.closest('[data-actor-role]');if(!role)return;try{project=await api(`/api/projects/${project.id}/actors/${role.dataset.actorRole}/role`,{method:'PATCH',body:JSON.stringify({role:role.value})});projectEpoch++;}finally{actorMarkupKey='';render();}}));
const shootingRecipes={
 space:['관객에게 장소와 상황을 먼저 보여 줍니다.','현재 사건의 공간과 시간, 사람의 상대 위치가 읽히는 도입 샷을 제안해 줘. 공간 자체가 정보면 인물 없는 화면도 고려하되 기존 사건과 출연 의도는 보존해 줘.'],
 conversation:['마스터·어깨 너머·싱글·반응을 목적에 맞게 선택합니다.','대화 상대의 좌우 위치와 시선 축을 유지하고, 관계가 읽히는 투샷이나 어깨 너머·측면 구도를 제안해 줘. 모든 인물을 정면으로 세우지 말고 발화자와 듣는 사람의 반응을 구분해 줘. 인원수를 임의로 줄이지 마.'],
 action:['한 컷에는 명료한 행동 하나를 담습니다.','원인과 결과가 읽히도록 한 컷의 핵심 행동을 명료하게 제안해 줘. 손·몸·소품의 위치와 이동 방향을 구체화하고, 복잡한 연쇄 행동은 억지로 압축하지 말고 필요한 추가 컷을 연출 이유에 제안해 줘.'],
 reaction:['정면 대사 대신 사건을 받아들이는 반응을 담습니다.','방금 일어난 사건에 대한 시선·호흡·손의 정지·표정 변화 중 의미 있는 반응을 제안해 줘. 카메라를 바라보는 포즈 대신 장면 속 상대나 대상에게 반응하도록 해 줘. 기존 대사는 임의로 삭제하거나 추가하지 마.'],
 detail:['소품을 다시 보여 줄 때 모양과 상태를 유지합니다.','현재 이야기에서 중요한 소품이나 손의 행동을 인서트로 보여 주는 구도를 제안해 줘. 소품의 색·형태·누가 어느 손에 들었는지·화면 방향을 유지해 줘. 새 핵심 단서를 임의로 발명하지 마.'],
 continuation:['앞 컷의 상태를 확인한 뒤 다음 행동으로 이어갑니다.','앞 장면의 마지막 상태에서 이어지는 동작을 제안해 줘. 의상·날씨·광원·소품·손·시선·이동 방향을 유지하고 같은 행동을 처음부터 반복하지 마. 실제 마지막 프레임 연결은 별도의 이어받기 버튼으로 선택한다는 점을 고려해 줘.']
};
function buildShootingRequest(recipe,intent,shot){
 const rule=shootingRecipes[recipe];if(!rule)throw new Error('촬영 목적을 선택해 주세요.');
 return ['촬영 도우미 요청: '+rule[1],intent.trim()?'사용자가 원하는 변화: '+intent.trim():'',
 '현재 장면: '+(shot?.description||''),
 '배우 참조는 인물 정체성을 위한 자료다. 참조 사진의 정면 포즈·배경을 현재 구도로 복제하지 말고, 이번 장면의 행동과 사람이 고정한 구도를 우선해 줘. 의상·소품·장소의 명시된 상태는 유지하고 참조에 없는 것을 실제로 첨부했다고 쓰지 마.',
 '전체 스토리와 앞뒤 컷을 참고해 이미지에는 대표 순간 하나, 영상에는 그 순간 이후의 한 행동과 동기 있는 카메라를 제안해 줘. 대사 원문과 발화자는 보존하고 연기 메모를 발화 대사에 섞지 마. 처리할 수 없는 사항은 경고로 밝혀 줘.'].filter(Boolean).join('\n\n');
}
$('shooting-recipe').onchange=()=>{$('shooting-recipe-note').textContent=shootingRecipes[$('shooting-recipe').value]?.[0]||'';};
$('open-shooting-helper').onclick=()=>{document.body.classList.add('scene-editor-open');$('direction-tab').onclick();$('shooting-helper').open=true;const helperKey=project.id+':'+selected;if($('shooting-helper').dataset.helperScene!==helperKey){$('shooting-intent').value='';$('shooting-helper').dataset.helperScene=helperKey;}$('shooting-recipe').onchange();const s=scene();$('shooting-reference-note').textContent='이 컷의 배우: '+(project.actors.filter(a=>s.actorIds.includes(a.id)).map(a=>a.name).join(' · ')||'인물 없는 배경')+' · 배우 사진은 정체성, 키프레임은 장면 구성을 확인합니다.';$('shooting-helper').scrollIntoView({behavior:'smooth',block:'center'});};
$('shooting-build').onclick=attempt(()=>{if(!scene()||readOnly()||requestBusy('direction',selected))return;$('director-request').value=buildShootingRequest($('shooting-recipe').value,$('shooting-intent').value,scene());$('director-request').focus();toast('연출 요청문을 만들었습니다. 수정한 뒤 AI 제안을 받으세요.');});
$('director-suggest').onclick=attempt(async()=>{
 await saveSceneDraft();const key=project.id,target=selected;if(requestBusy('direction',target))return;
 const instruction=$('director-request').value.trim()||'전체 이야기와 현재 장면 설명을 참고해 이미지와 영상 프롬프트를 일치하게 제안해 줘. 인물, 행동 주체와 대상, 소품, 장소와 사건 순서를 보존하고 사람이 지정한 구도와 카메라를 지켜줘. 이미지는 대표 순간을, 영상은 그 순간에서 이어지는 동작을 묘사해 줘. 반영하기 어려운 내용은 경고로 알려줘.';
 const token=`${key}:direction:${target}`;submitting.set(token,{projectId:key,kind:'direction',target,state:'submitting'});render();
 try{const result=await api(`/api/projects/${key}/scenes/${target}/direction`,{method:'POST',body:JSON.stringify({instruction})});if(project?.id===key){project.jobs=project.jobs||[];project.jobs.push({id:result.jobId,kind:'direction',target,state:'queued',message:'GPU 순서를 기다리고 있습니다.'});}toast('연출 제안을 대기열에 추가했습니다.');}
 finally{submitting.delete(token);render();}await refresh();
});
document.addEventListener('click',attempt(async e=>{
 const reviewCut=e.target.closest('[data-review-cut]');if(reviewCut){selected=reviewCut.dataset.reviewCut;view='video';previewKey='';workspaceMode='cuts';render();return;}
 const editShot=e.target.closest('[data-edit-shot]');if(editShot){workspaceMode='cuts';selected=editShot.dataset.editShot;previewKey='';render();document.body.classList.add('scene-editor-open');$('scene-summary').scrollIntoView({behavior:'smooth',block:'center'});return;}
 const shot=e.target.closest('[data-scene]');if(shot){workspaceMode='cuts';selected=shot.dataset.scene;previewKey='';render();}
 const tab=e.target.closest('[data-view]');if(tab){view=tab.dataset.view;previewKey='';render();}
 const upload=e.target.closest('[data-upload]');if(upload){uploadActor=upload.dataset.upload;$('portrait-file').click();}
 const voices=e.target.closest('[data-voice-candidates]');if(voices){voiceCandidateActor=voices.dataset.voiceCandidates;const actor=project.actors.find(a=>a.id===voiceCandidateActor);$('voice-candidates-title').textContent=actor.name+' · 목소리 후보';$('voice-description').value=actor.voiceDirection||(/[가-힣]/.test(actor.voiceDescription||'')?actor.voiceDescription:actor.description)||'';renderVoiceCandidates();$('voice-candidates-dialog').showModal();return;}
 const chosenVoice=e.target.closest('[data-select-voice]');if(chosenVoice){project=await api(`/api/projects/${project.id}/actors/${voiceCandidateActor}/voice-select`,{method:'POST',body:JSON.stringify({reference:chosenVoice.dataset.selectVoice})});render();return;}
 const voiceUpload=e.target.closest('[data-voice-upload]');if(voiceUpload){uploadVoiceActor=voiceUpload.dataset.voiceUpload;$('voice-file').click();}
 const character=e.target.closest('[data-character]');if(character)openCharacter(character.dataset.character);
 const candidate=e.target.closest('[data-select-candidate]');if(candidate){project=await api(`/api/projects/${project.id}/actors/${editingActor}/select`,{method:'POST',body:JSON.stringify({portrait:candidate.dataset.selectCandidate})});editorKey='';previewKey='';render();toast('캐릭터를 선택했습니다. 새 외형을 적용할 장면을 다시 생성해 주세요.');}
 const direction=e.target.closest('[data-apply-direction]');if(direction){project=await api(`/api/projects/${project.id}/scenes/${selected}/direction/apply`,{method:'POST',body:JSON.stringify({proposalId:direction.dataset.applyDirection})});editorKey='';previewKey='';render();if(direction.dataset.renderDirection)await generate('image',selected);else toast('연출을 적용했습니다. 이미지를 다시 생성해 주세요.');}
 if(e.target.closest('#open-check')){view='check';previewKey='';render();}
 const sceneImage=e.target.closest('[data-select-scene-image]');if(sceneImage){
  project=await api(`/api/projects/${project.id}/scenes/${candidateScene}/image-candidates/select`,{method:'POST',body:JSON.stringify({candidateId:sceneImage.dataset.selectSceneImage})});projectEpoch++;previewKey='';view='image';sceneCandidateKey='';render();toast('이미지를 적용했습니다. 기존 결과는 이전 버전에 보관했습니다. 새 영상·음성을 생성해 주세요.');return;
 }
 const remove=e.target.closest('[data-delete-project]');if(remove){await openDeleteProject(remove.dataset.deleteProject);return;}
 const hide=e.target.closest('[data-hide-project]');if(hide){openLock(hide.dataset.hideProject,'hide');return;}
 const unlock=e.target.closest('[data-unlock-project]');if(unlock){openLock(unlock.dataset.unlockProject,unlock.dataset.pending==='true'?'hide':'unlock');return;}
 const edit=e.target.closest('[data-edit-project]');if(edit){openProjectEdit(projects.find(p=>p.id===edit.dataset.editProject));return;}
 const item=e.target.closest('[data-project]');if(item){$('project-dialog').close();await selectProject(await api(`/api/projects/${item.dataset.project}`));}
}));
$('portrait-file').onchange=attempt(async e=>{const file=e.target.files[0];if(!file)return;if(file.size>6*1024*1024)throw new Error('사진은 6MB 이하로 올려 주세요.');toast('배우 기준 사진의 얼굴을 확인합니다.');project=await api(`/api/projects/${project.id}/actors/${uploadActor}/portrait`,{method:'PUT',body:file,headers:{'Content-Type':file.type}});e.target.value='';previewKey='';render();toast('배우 기준을 바꿨습니다. 장면을 다시 생성해 주세요.');});
$('voice-file').onchange=attempt(async e=>{const file=e.target.files[0];if(!file)return;if(file.size>6*1024*1024)throw new Error('음성은 6MB 이하로 올려 주세요.');const text=window.prompt('기준 음성에서 읽은 대사를 입력해 주세요. (3~20초 녹음)');if(!text)return;project=await api(`/api/projects/${project.id}/actors/${uploadVoiceActor}/voice`,{method:'PUT',body:file,headers:{'Content-Type':file.type,'X-Reference-Text':encodeURIComponent(text)}});e.target.value='';render();toast('배우 기준 목소리를 바꿨습니다. 대사와 입 모양을 다시 생성해 주세요.');});
$('clip-source').onchange=()=>{clipVersion=$('clip-source').value;previewKey='';renderPreview();};
$('play').onclick=()=>{view='video';previewKey='';render();const video=$('preview').querySelector('video');if(video)video.play().catch(()=>{});};
$('mode').onchange=()=>render();
$('models-tab').onclick=()=>{$('models-tab').classList.add('selected');$('direction-tab').classList.remove('selected');$('direction-settings').hidden=true;$('model-settings').hidden=false;};
$('direction-tab').onclick=()=>{$('direction-tab').classList.add('selected');$('models-tab').classList.remove('selected');$('direction-settings').hidden=false;$('model-settings').hidden=true;};
function reset(){localStorage.removeItem('sceneProject');location.href='/?new=1';}
$('new-project').onclick=()=>{localStorage.removeItem('sceneProject');location.href='/?new=1';};
function filteredProjects(){
 const query=$('project-search').value.trim().toLocaleLowerCase('ko-KR');
 const result=projects.filter(p=>[p.title,p.description,p.scenario,p.synopsis].join(' ').toLocaleLowerCase('ko-KR').includes(query));
 const sort=$('project-sort').value;
 return result.sort((a,b)=>sort==='title'?a.title.localeCompare(b.title,'ko'):sort==='created'?b.createdAt-a.createdAt:(b.updatedAt||b.createdAt)-(a.updatedAt||a.createdAt));
}
function renderProjects(){
 const matches=filteredProjects();
 $('project-count').textContent=`표시 ${projects.length}개${hiddenCount?` · 잠긴 항목 ${hiddenCount}개 숨김`:''}${matches.length!==projects.length?` · 검색 결과 ${matches.length}개`:''}`;
 $('project-list').innerHTML=matches.length?matches.map(p=>{
  const scenes=p.scenes||[], images=scenes.filter(s=>s.image).length,videos=scenes.filter(s=>s.video).length;
  const thumbnail=p.deleting?null:scenes.find(s=>s.image)?.image||(p.actors||[]).find(a=>a.portrait)?.portrait;
  const status=p.episodeCount>1?`${p.episodeCount}개 회차`:p.export?(p.export.isDraft?'초안 영상':'완성 영상'):videos?`영상 ${videos}/${scenes.length}`:images?`이미지 ${images}/${scenes.length}`:scenes.length?'시나리오 준비':'이야기 구상';
  return `<article class="project-card ${p.id===project?.id?'current':''}"><button class="project-open" data-project="${esc(p.id)}" ${p.deleting?'disabled':''} aria-label="${esc(p.title)} 열기"><div class="project-cover">${thumbnail?`<img loading="lazy" src="/api/projects/${encodeURIComponent(p.id)}/media/${encodeURIComponent(thumbnail)}" alt="">`:'<span aria-hidden="true">◈</span>'}<span class="badge">${p.deleting?'삭제 정리 필요':`${p.protected?'⌑ 잠금 해제됨 · ':''}${esc(status)}`}</span></div><div class="project-card-copy"><span class="small-label">${p.id===project?.id?'현재 작업 중':'프로젝트 열기 →'}</span><h3>${esc(p.title)}</h3><p>${esc(p.description||p.synopsis||p.scenario)}</p></div></button><div class="project-card-footer"><time>${new Date((p.updatedAt||p.createdAt)*1000).toLocaleDateString('ko-KR')} · ${p.updatedAt?'정보 수정':'생성'}</time><button class="button secondary compact" data-edit-project="${esc(p.id)}" ${p.deleting?'disabled':''} aria-label="${esc(p.title)} 정보 수정">✎ 정보 수정</button>${p.protected||p.deleting?'':`<button class="button secondary compact" data-hide-project="${esc(p.id)}">잠금·숨기기</button>`}<button class="button danger compact" data-delete-project="${esc(p.id)}" aria-label="${esc(p.title)} 삭제">${p.deleting?'삭제 재시도':'삭제'}</button></div></article>`;
 }).join(''):`<div class="library-empty"><h3>${projects.length?'검색 결과가 없습니다':hiddenCount?'잠긴 프로젝트가 숨겨져 있습니다':'첫 이야기를 만들어 보세요'}</h3><p>${projects.length?'다른 제목이나 시나리오의 단어로 검색해 보세요.':hiddenCount?'‘전체 잠금 해제’로 저장된 이야기를 다시 확인하세요.':'위의 ‘새 이야기’로 프로젝트를 시작할 수 있습니다.'}</p></div>`;
}
function showAccessMode(mode){
 const shared=mode==='shared';
 $('library-title').textContent=shared?'프로젝트 · 공용 데모':'내 프로젝트';
 $('library-note').textContent=shared?'로그인 없이 이 데모의 프로젝트를 함께 열고 편집합니다.':mode==='account'?'로그인한 계정의 프로젝트만 표시합니다.':'만들던 이야기와 완성 영상을 한곳에서 찾으세요.';
 $('projects-top').textContent=shared?'▦ 프로젝트':'▦ 내 프로젝트';
 $('vault-open').hidden=mode!=='account';$('library-visibility').hidden=mode!=='account';
}
function applyLibrary(data){
 projects=data.projects||[];lockedCount=data.lockedCount||0;hiddenCount=data.hiddenCount||0;showAccessMode(data.accessMode);
 const label=hiddenCount?`전체 잠금 해제 (${lockedCount})`:lockedCount?'전체 다시 잠그기':'잠긴 항목 없음';
 $('library-visibility').textContent=label;$('library-visibility').disabled=!lockedCount||visibilityBusy;
 $('vault-open').textContent=hiddenCount?`잠긴 항목 · ${lockedCount}`:lockedCount?'전체 잠금 해제됨':'잠긴 항목';
 $('vault-note').textContent=hiddenCount?`잠긴 프로젝트 ${lockedCount}개가 숨겨져 있습니다. 계정 비밀번호를 확인하면 모든 프로젝트·회차의 잠금을 한 번에 해제합니다.`:lockedCount?'전체 잠금이 해제되어 있습니다. ‘전체 다시 잠그기’를 누르기 전까지 유지됩니다.':'잠긴 프로젝트가 없습니다.';
 $('vault-show').hidden=!hiddenCount;$('vault-hide').hidden=!lockedCount||hiddenCount===lockedCount;
 $('vault-list').textContent=hiddenCount?'잠근 이야기는 삭제되지 않았습니다. 전체 잠금 해제를 누르면 내 프로젝트에서 찾을 수 있습니다.':lockedCount?'내 프로젝트에서 잠금 해제된 이야기를 선택하세요.':'';
 renderProjects();
}
async function openProjects(){
 if(!$('project-dialog').open)$('project-dialog').showModal();$('project-search').value='';$('project-list').innerHTML='<p class="hint">프로젝트를 불러오는 중입니다…</p>';$('project-count').textContent='';
 try{const data=await api('/api/projects');applyLibrary(data);$('project-search').focus();}
 catch(e){$('project-list').textContent='프로젝트를 불러오지 못했습니다. 닫은 뒤 다시 열어 주세요.';throw e;}
}
function openProjectEdit(p){
 if(!p||p.readOnly)return;
 editingProject=p.id;$('project-name').value=p.title||'';$('project-intro').value=p.description||'';$('project-edit-error').hidden=true;$('project-edit-dialog').showModal();$('project-name').focus();
}
$('projects').onclick=attempt(openProjects);
$('projects-top').onclick=attempt(openProjects);
$('project-search').oninput=renderProjects;
$('project-sort').onchange=renderProjects;
$('library-new').onclick=reset;
$('edit-project').onclick=()=>openProjectEdit(project);
$('close-project-edit').onclick=()=>$('project-edit-dialog').close();
$('project-edit-form').onsubmit=async e=>{
 e.preventDefault();const key=editingProject,title=$('project-name').value.trim();
 if(!title){$('project-edit-error').textContent='프로젝트 제목을 입력해 주세요.';$('project-edit-error').hidden=false;return;}
 $('save-project').disabled=true;$('save-project').textContent='저장 중…';$('project-edit-error').hidden=true;
 try{
  const updated=await api(`/api/projects/${key}`,{method:'PATCH',body:JSON.stringify({title,description:$('project-intro').value.trim()})});
  projects=projects.map(p=>p.id===key?updated:p);
  if(project?.id===key){projectEpoch++;project=updated;render();}
  renderProjects();$('project-edit-dialog').close();toast('프로젝트 제목과 소개를 저장했습니다.');
 }catch(error){$('project-edit-error').textContent=error.message;$('project-edit-error').hidden=false;}
 finally{$('save-project').disabled=false;$('save-project').textContent='변경사항 저장';}
};
$('close-dialog').onclick=()=>$('project-dialog').close();
function openCharacter(id){editingActor=id;candidateMarkupKey='';const actor=project.actors.find(a=>a.id===id);$('character-title').textContent=`${actor.name} · 캐릭터 후보`;$('character-description').value=actor.description||'';$('character-prompt').value=actor.visualPrompt||'';renderCharacterDialog();$('character-dialog').showModal();}
function renderCharacterDialog(){
 if(!editingActor)return;
 const actor=project?.actors.find(a=>a.id===editingActor);if(!actor)return;
 const working=actorBusy(actor.id),candidates=actor.candidates||[],key=JSON.stringify([actor.portrait,candidates,working]);
 $('generate-character').disabled=working||readOnly();
 const job=(project.jobs||[]).filter(j=>j.target===actor.id&&j.kind==='character').at(-1);$('character-progress').textContent=job?.kind==='character'?job.state==='done'?'새 후보가 준비되었습니다. 원하는 후보를 선택하거나 다시 생성하세요.':job.message:'같은 설명도 매번 다른 시드로 새 후보를 만듭니다. 이전 후보는 함께 보관합니다.';
 if(candidateMarkupKey===key)return;candidateMarkupKey=key;
 $('character-candidates').innerHTML=candidates.length?candidates.map((c,i)=>`<article class="character-candidate ${actor.portrait===c.portrait?'selected':''}"><img src="${url(c.portrait)}" alt="${esc(actor.name)} 후보 ${i+1}"><span>후보 ${i+1}${actor.portrait===c.portrait?' · 현재 사용 중':''}</span><button class="button ${actor.portrait===c.portrait?'secondary':'primary'}" data-select-candidate="${esc(c.portrait)}" ${working||readOnly()||c.selectable===false||actor.portrait===c.portrait?'disabled':''}>${c.selectable===false?'얼굴 검토 · 다시 생성':actor.portrait===c.portrait?'✓ 선택됨':'이 캐릭터 사용'}</button></article>`).join(''):'<p class="hint">아직 후보가 없습니다. 원하는 외형을 적고 첫 후보를 만들어 보세요.</p>';
}
$('close-character').onclick=()=>$('character-dialog').close();
$('generate-character').onclick=attempt(async()=>{if(actorBusy(editingActor))return;$('generate-character').disabled=true;await api(`/api/projects/${project.id}/actors/${editingActor}/candidates`,{method:'POST',body:JSON.stringify({description:$('character-description').value.trim(),visualPrompt:$('character-prompt').value.trim()})});toast('새 후보를 만듭니다. 현재 선택은 유지합니다.');await refresh();});
async function init(){
 try{
  const library=await api('/api/projects');applyLibrary(library);
  if(library.accessMode==='account'){
   const auth=await api('/api/auth/me');$('account-name').textContent=auth.user?.username||'';$('account-name').hidden=false;$('logout').hidden=false;
   $('logout').onclick=attempt(async()=>{await api('/api/auth/logout',{method:'POST'});localStorage.removeItem('sceneProject');location.replace('/login');});
  }
  [health,{project:showcase}]=await Promise.all([api('/api/health'),api('/api/showcase').catch(()=>({project:null}))]);
  const linked=new URLSearchParams(location.search).get('project');
  const saved=linked||localStorage.getItem('sceneProject');
  if(saved&&saved!=='showcase'){try{await selectProject(await api(`/api/projects/${saved}`));}catch{localStorage.removeItem('sceneProject');}}
  else if(!new URLSearchParams(location.search).has('new')&&showcase){await selectProject(showcase);}
  if(showcase){const button=$('load-showcase');if(button){button.hidden=false;button.onclick=()=>selectProject(showcase);}}
  render();
 }catch(e){toast(e.message);}
 setInterval(refresh,3500);
}

$('edit-story').onclick=()=>{if(!project||readOnly())return;$('revision-scenario').value=project.scenario;$('story-revision-dialog').showModal();};
$('edit-story-step').onclick=()=>{if(project&&!readOnly())$('edit-story').onclick();else $('scenario').focus();};
$('edit-story-step').onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();$('edit-story-step').onclick();}};
$('close-story-revision').onclick=()=>$('story-revision-dialog').close();
$('save-story-revision').onclick=attempt(async()=>{const button=$('save-story-revision');button.disabled=true;try{const text=$('revision-scenario').value.trim();if(text.length<10)throw new Error('시나리오를 10자 이상 입력해 주세요.');const revised=await api(`/api/projects/${project.id}/revisions`,{method:'POST',body:JSON.stringify({scenario:text,genre:project.genre,storyMode:project.storyMode||'expand',targetDuration:project.targetDuration||60,aspectRatio:project.aspectRatio||'9:16'})});$('story-revision-dialog').close();await selectProject(revised);$('scenario').focus();toast('이전 결과를 보존하고 수정본을 저장했습니다. 시나리오를 확장하면 새 장면이 만들어집니다.');}finally{button.disabled=false;}});
$('previous-story').onclick=attempt(async()=>{if(project?.parentProjectId)await selectProject(await api(`/api/projects/${project.parentProjectId}`));});

let lockingProject=null,lockAction='unlock';
function openLock(key,action){
 lockingProject=key;lockAction=action;$('lock-password').value='';$('lock-account-password').value='';$('lock-error').hidden=true;
 const setup=action==='hide',all=action==='show';$('lock-heading').textContent=all?'전체 잠금 해제':setup?'비밀번호 설정 · 프로젝트 숨기기':'프로젝트 잠금 해제';
 $('account-password-label').hidden=!(setup||all);$('lock-account-password').hidden=!(setup||all);$('lock-account-password').required=setup||all;
 $('project-password-label').hidden=all;$('lock-password').hidden=all;$('lock-password').required=!all;
 $('lock-password').minLength=setup?8:1;$('lock-note').textContent=all?'현재 로그인 계정의 비밀번호를 입력하세요. 내 잠긴 프로젝트와 모든 회차를 한 번에 해제합니다. 다시 잠그기 전까지 유지됩니다.':setup?'제목과 썸네일까지 일반 목록에서 숨깁니다. 새 프로젝트 비밀번호를 8자 이상 설정하세요.':'프로젝트 비밀번호를 입력하세요.';
 $('lock-dialog').showModal();
 $(setup||all?'lock-account-password':'lock-password').focus();
}
$('lock-close').onclick=()=>{$('lock-form').reset();$('lock-dialog').close();};
$('vault-close').onclick=()=>$('vault-dialog').close();
$('vault-open').onclick=attempt(async()=>{
 applyLibrary(await api('/api/projects'));
 $('vault-dialog').showModal();
});
$('vault-show').onclick=()=>openLock(null,'show');
$('vault-hide').onclick=attempt(hideLockedProjects);
$('library-visibility').onclick=attempt(async()=>{if(hiddenCount)openLock(null,'show');else await hideLockedProjects();});
async function hideLockedProjects(){
 if(visibilityBusy)return;visibilityBusy=true;
 try{
  const data=await api('/api/vault/visibility',{method:'POST',body:JSON.stringify({action:'hide'})});
  applyLibrary(data);$('vault-dialog').close();
  if(project?.protected){localStorage.removeItem('sceneProject');location.replace('/?new=1');return;}
  toast('전체 프로젝트를 다시 잠갔습니다.');
 }finally{visibilityBusy=false;$('library-visibility').disabled=!lockedCount;}
}
$('lock-form').onsubmit=async e=>{
 e.preventDefault();const button=e.submitter;button.disabled=true;
 try{
 const result=await api(lockAction==='show'?'/api/vault/visibility':`/api/projects/${lockingProject}/lock`,{method:'POST',body:JSON.stringify({action:lockAction,password:$('lock-password').value,accountPassword:$('lock-account-password').value})});
 $('lock-form').reset();$('lock-dialog').close();$('vault-dialog').close();
 if(lockAction==='show'){applyLibrary(result);await openProjects();toast('전체 잠금을 해제했습니다.');}
 else if(lockAction==='unlock'){if($('project-dialog').open)$('project-dialog').close();await selectProject(result);}
 else{if($('project-dialog').open)$('project-dialog').close();if(project?.protected||project?.id===lockingProject||project?.seriesId===lockingProject){localStorage.removeItem('sceneProject');location.replace('/?new=1');}else await openProjects();}
 }catch(error){$('lock-error').textContent=error.message;$('lock-error').hidden=false;}finally{button.disabled=false;}
};
function renderEpisodes(){
 const panel=$('episode-navigation');if(!panel)return;panel.hidden=!project;
 if(!project)return;
 const episodes=project.episodes?.length?project.episodes:[{id:project.id,title:project.title,number:1}];
 const signature=JSON.stringify(episodes)+project.id;
 if(panel.dataset.signature!==signature){$('episode-select').innerHTML=episodes.map(p=>`<option value="${esc(p.id)}" ${p.id===project.id?'selected':''}>시즌 ${p.season||1} · ${p.number}화 · ${esc(p.title)}</option>`).join('');panel.dataset.signature=signature;}
 $('new-episode').disabled=readOnly();
}
$('episode-select').onchange=attempt(async e=>{await selectProject(await api(`/api/projects/${e.target.value}`));});
$('new-episode').onclick=()=>{$('episode-season').value=project?.seasonNumber||1;$('episode-story').value='';$('episode-notes').value=project?.continuityNotes||'';$('episode-dialog').showModal();};
$('episode-close').onclick=()=>$('episode-dialog').close();
$('episode-form').onsubmit=attempt(async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;try{const next=await api(`/api/projects/${project.id}/episodes`,{method:'POST',body:JSON.stringify({seasonNumber:Number($('episode-season').value),scenario:$('episode-story').value,continuityNotes:$('episode-notes').value})});$('episode-dialog').close();await selectProject(next);toast('배우와 이전 회차를 이어받았습니다. 이야기 초안을 확장해 주세요.');}finally{button.disabled=false;}});
$('toggle-lab').onclick=()=>{const simple=document.body.classList.toggle('mode-simple');$('toggle-lab').textContent=simple?'실험실·상세 연출':'추천 제작으로 돌아가기';};

let voiceCandidateActor=null,voiceMarkupKey='';
function renderVoiceCandidates(){
 if(!voiceCandidateActor||!project)return;
 const actor=project.actors.find(a=>a.id===voiceCandidateActor);if(!actor)return;
 $('voice-candidate-generate').disabled=actorBusy(actor.id)||readOnly();
 const voiceJob=(project.jobs||[]).filter(j=>j.kind==='voice_candidate'&&j.target===actor.id).at(-1);$('voice-candidate-status').textContent=voiceJob?voiceJob.error||voiceJob.message||voiceJob.state:'새 후보를 만들어 들어 보고 선택하세요. 다른 배우도 요청할 수 있습니다.';
 const choices=[...(actor.voiceCandidates||[])];if(actor.voiceReference&&!choices.some(v=>v.voiceReference===actor.voiceReference))choices.unshift({voiceReference:actor.voiceReference,voiceDescription:actor.voiceDirection||'현재 고정된 배우 목소리'});
 const key=project.id+':'+actor.id+':'+JSON.stringify(choices)+':'+busy();if(key===voiceMarkupKey)return;voiceMarkupKey=key;
 $('voice-candidate-list').innerHTML=choices.map((v,i)=>`<article><p>후보 ${i+1} · ${esc(v.voiceDescription||'기준 목소리')}</p><audio controls preload="none" src="${url(v.voiceReference)}"></audio><button class="button secondary" data-select-voice="${esc(v.voiceReference)}" ${busy()||actor.voiceReference===v.voiceReference?'disabled':''}>${actor.voiceReference===v.voiceReference?'사용 중':'이 목소리 사용'}</button></article>`).join('')||'<p class="hint">목소리를 설명하고 후보를 만들어 보세요.</p>';
}
$('voice-candidates-close').onclick=()=>$('voice-candidates-dialog').close();
$('voice-candidate-generate').onclick=attempt(async()=>{if(actorBusy(voiceCandidateActor))return;$('voice-candidate-generate').disabled=true;await api(`/api/projects/${project.id}/actors/${voiceCandidateActor}/voice-candidates`,{method:'POST',body:JSON.stringify({description:$('voice-description').value})});toast('목소리 후보 생성을 접수했습니다.');await refresh();});
$('lock-current').onclick=attempt(hideLockedProjects);

$('edit-selected-scene').onclick=()=>{document.body.classList.toggle('scene-editor-open');};
$('insert-after').onclick=()=>$('add-scene').onclick();
$('upload-start').onclick=()=>{if(project&&scene()&&!busy())$('start-image-file').click();else toast('장면을 선택하고 진행 중인 작업이 끝난 뒤 올려 주세요.');};
$('start-image-file').onchange=attempt(async e=>{const file=e.target.files[0];if(!file)return;project=await api(`/api/projects/${project.id}/scenes/${selected}/start-image`,{method:'PUT',body:file,headers:{'Content-Type':file.type}});e.target.value='';previewKey='';render();});
async function moveScene(delta){if(!project||busy())return;const ids=project.scenes.map(s=>s.id),index=ids.indexOf(selected),next=index+delta;if(next<0||next>=ids.length)return;[ids[index],ids[next]]=[ids[next],ids[index]];project=await api(`/api/projects/${project.id}/scene-order`,{method:'POST',body:JSON.stringify({sceneIds:ids})});render();}
$('move-scene-left').onclick=attempt(()=>moveScene(-1));$('move-scene-right').onclick=attempt(()=>moveScene(1));

$('add-actor').onclick=()=>$('actor-add-dialog').showModal();
$('actor-add-close').onclick=()=>$('actor-add-dialog').close();
$('actor-add-form').onsubmit=attempt(async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;try{const description=$('actor-add-description').value;project=await api(`/api/projects/${project.id}/actors`,{method:'POST',body:JSON.stringify({name:$('actor-add-name').value,description,visualPrompt:description})});$('actor-add-dialog').close();render();$('cast-details').open=true;toast('배우를 등록했습니다. 후보를 만들거나 사진·목소리를 올려 주세요.');}finally{button.disabled=false;}});

$('plan-to-cast').onclick=()=>{$('cast-details').open=true;$('cast-details').scrollIntoView({behavior:'smooth',block:'start'});};
$('plan-to-cuts').onclick=()=>setWorkspaceMode('cuts');
$('review-back-cuts').onclick=()=>setWorkspaceMode('cuts');
document.querySelectorAll('[data-work-mode]').forEach(el=>{el.onclick=()=>setWorkspaceMode(el.dataset.workMode);el.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();el.onclick();}};});
$('produce-from-plan').onclick=()=>{ $('produce-film').click(); };
$('produce-film').onclick=attempt(async()=>{await generate('produce');view='video';previewKey='';render();});


$('professional-replan').onclick=attempt(async()=>{const p=await api(`/api/projects/${project.id}/revisions`,{method:'POST',body:JSON.stringify({scenario:project.scenario,genre:project.genre,storyMode:project.storyMode||'expand',targetDuration:project.targetDuration||60,aspectRatio:project.aspectRatio||'9:16',professionalCoverage:true})});await selectProject(p);await generate('plan');toast('원본은 보존하고 촬영감독 구성의 새 수정본을 기획합니다.');});


async function openDeleteProject(key){
 if(deletionBusy)return;
 const data=await api(`/api/projects/${key}/deletion`);deletingProject=key;deletionPreview=data;
 $('delete-title').textContent=data.title;$('delete-confirm').value='';$('delete-error').hidden=true;
 $('delete-summary').textContent=`함께 삭제할 프로젝트·회차 ${data.projects.length}개 · 서버 파일 ${data.fileCount}개 (${(data.bytes/1024/1024).toFixed(1)} MB)${data.cloud?' · S3 사본 포함':''}${data.busy?' · 진행·대기 중인 작업이 있어 지금은 삭제할 수 없습니다.':''}`;
 $('delete-projects').innerHTML=data.projects.map(p=>`<li>${esc(p.title)}</li>`).join('');
 $('delete-submit').disabled=true;$('delete-submit').textContent='프로젝트·회차와 리소스 영구 삭제';$('delete-dialog').showModal();$('delete-confirm').focus();
}
$('delete-dialog').oncancel=e=>{if(deletionBusy)e.preventDefault();};
$('delete-confirm').oninput=()=>{$('delete-submit').disabled=!deletionPreview||deletionPreview.busy||$('delete-confirm').value!==deletionPreview.title;};
$('delete-close').onclick=$('delete-cancel').onclick=()=>{$('delete-form').reset();$('delete-dialog').close();};
$('delete-form').onsubmit=async e=>{
 e.preventDefault();if(deletionBusy||!deletionPreview||deletionPreview.busy||$('delete-confirm').value!==deletionPreview.title)return;deletionBusy=true;
 const button=$('delete-submit');button.disabled=true;button.textContent='리소스 정리 중…';$('delete-close').disabled=$('delete-cancel').disabled=true;
 try{
  const result=await api(`/api/projects/${deletingProject}`,{method:'DELETE',body:JSON.stringify({confirmTitle:$('delete-confirm').value,projectIds:deletionPreview.projects.map(p=>p.id)})});
  $('delete-form').reset();$('delete-dialog').close();
  if(result.deletedIds.includes(project?.id)){localStorage.removeItem('sceneProject');location.replace('/?new=1');return;}
  await openProjects();toast('프로젝트와 생성 리소스를 삭제했습니다.');
 }catch(error){$('delete-error').textContent=error.message;$('delete-error').hidden=false;}
 finally{deletionBusy=false;button.disabled=false;button.textContent='프로젝트·회차와 리소스 영구 삭제';$('delete-close').disabled=$('delete-cancel').disabled=false;}
};


$('sound-file').onchange=attempt(async()=>{const file=$('sound-file').files[0];if(!file)return;try{await saveSceneDraft();project=await api(`/api/projects/${project.id}/scenes/${selected}/soundtrack`,{method:'PUT',headers:{'Content-Type':file.type||'application/octet-stream'},body:file});projectEpoch++;render();toast('음원을 저장했습니다. 전체 영상을 다시 내보내면 대사와 함께 믹싱됩니다.');}finally{$('sound-file').value='';}});
$('remove-sound').onclick=attempt(async()=>{project=await api(`/api/projects/${project.id}/scenes/${selected}/soundtrack`,{method:'DELETE'});projectEpoch++;render();toast('이 컷에서 음원을 해제했습니다. 원본 파일은 보관합니다.');});

const emotionLabels={neutral:'중립',urgent:'다급함',anxious:'불안',angry:'분노',whisper:'속삭임',shocked:'충격',sad:'슬픔',firm:'단호함'};
let performanceLines=[];
function renderLinePerformances(s){
 performanceLines=(s?.dialogue||'').split(/\n+/).filter(x=>x.trim()).map(line=>{const i=line.indexOf(':');const name=i>=0?line.slice(0,i).trim():'';const text=(i>=0?line.slice(i+1):line).replace(/[「」“”"]/g,'').trim();const actor=project.actors.find(a=>a.name===name||a.id===name)||((s.actorIds||[]).length===1?project.actors.find(a=>a.id===s.actorIds[0]):null);if(!actor)return null;const old=(s.dialogueDirections||[]).find(x=>x.actorId===actor.id&&x.text===text);return {actorId:actor.id,text,emotion:old?.emotion||'neutral',direction:old?.direction||''};}).filter(Boolean);
 $('line-performances').innerHTML=performanceLines.map((x,i)=>`<article class="line-performance"><strong>${esc(project.actors.find(a=>a.id===x.actorId)?.name)}: ${esc(x.text)}</strong><label>감정<select data-line-emotion="${i}">${Object.entries(emotionLabels).map(([v,n])=>`<option value="${v}" ${v===x.emotion?'selected':''}>${n}</option>`).join('')}</select></label><label>발화 연기<textarea data-line-direction="${i}" rows="2" placeholder="예: 숨이 찬 빠른 보고. ‘폭발’에 강세, 두 문장 사이 짧은 숨.">${esc(x.direction)}</textarea></label></article>`).join('')||'<p class="hint">대사를 ‘배우 이름: 대사’로 입력하면 연기 지시를 설정할 수 있습니다. 대사 없는 샷에는 발화 연기를 추가하지 않습니다.</p>';
}
function performanceDraft(){const lines=performanceLines.map(x=>({...x}));document.querySelectorAll('[data-line-emotion]').forEach(el=>{if(lines[Number(el.dataset.lineEmotion)])lines[Number(el.dataset.lineEmotion)].emotion=el.value;});document.querySelectorAll('[data-line-direction]').forEach(el=>{if(lines[Number(el.dataset.lineDirection)])lines[Number(el.dataset.lineDirection)].direction=el.value;});return lines.filter(x=>x.emotion!=='neutral'||x.direction.trim());}
$('dialogue').onchange=()=>{renderLinePerformances({...scene(),dialogue:$('dialogue').value,dialogueDirections:performanceDraft()});};

$('planner-model').onchange=()=>{plannerChoice=$('planner-model').value;};
let plannerReportKey='';
function renderPlannerComparison(){
 const report=project?.plannerStudy;$('planner-comparison').hidden=!report;if(!report)return;
 const key=project.id+JSON.stringify(report);if(key===plannerReportKey)return;plannerReportKey=key;
 $('planner-comparison-note').textContent=report.basis;
 $('planner-comparison-results').innerHTML=`<p><a href="${url('planner-study-input-A.json')}" target="_blank" rel="noopener">A 입력·LLM 프롬프트 ↗</a> · <a href="${url('planner-study-input-B.json')}" target="_blank" rel="noopener">B 입력·LLM 프롬프트 ↗</a></p>`+(report.models||[]).map(m=>`<details><summary>${esc(m.name)} · ${esc(m.result)}</summary><p>${esc(m.note)}</p><div class="planner-pair">${(m.cases||[]).map(c=>`<article><strong>${esc(c.variant)} · ${c.seconds??'—'}초 생성</strong><p>${c.duration??'—'}초 / ${c.shots??'—'}샷 · ${c.score==null?'품질 점수 미부여':c.score+'/100'}</p><p>${esc(c.status)}</p>${c.planFile?`<a href="${url(c.planFile)}" target="_blank" rel="noopener">전체 촬영안 JSON ↗</a>`:''}</article>`).join('')}</div></details>`).join('');
}
init();

$('open-shot-repair').onclick=()=>{const shot=scene();if(!shot)return;$('shot-repair-dialog').dataset.shot=shot.id;$('continuity-notes').value=shot.continuityNotes||shot.continuityNote||'';$('shot-repair-instruction').value='';$('shot-repair-final-state').value=shot.imageContinuity||'';$('shot-repair-motion').value=shot.motionPrompt||'';renderShotRepair();$('shot-repair-dialog').showModal();};
function renderShotRepair(){if(!$('shot-repair-dialog').open&&!$('shot-repair-dialog').dataset.shot)return;const shot=project?.scenes.find(s=>s.id===$('shot-repair-dialog').dataset.shot);if(!shot)return;const r=shot.continuityReview;$('shot-continuity-result').textContent=r?[(r.sourceImage!==shot.image||r.sourceVideo!==shot.video?'현재 컷이 바뀌었습니다. 다시 검사하세요.':({issues:'문제 발견',review:'직접 확인 필요',no_issue_observed:'검사한 화면에서 뚜렷한 문제를 찾지 못했습니다.'}[r.status]||'검토 필요')),...(r.issues||[]).map(x=>'• '+x.detail),...(r.unknowns||[]).map(x=>'확인 필요: '+x)].join('\n'):'아직 시각 검사하지 않았습니다.';if(r?.suggestedImageEdit&&!$('shot-repair-instruction').value)$('shot-repair-instruction').value=r.suggestedImageEdit;const takes=(shot.takeHistory||[]).filter(t=>t.id&&t.before);$('shot-take-select').innerHTML=takes.slice().reverse().map(t=>`<option value="${esc(t.id)}">${esc(new Date(t.createdAt*1000).toLocaleString())} · ${esc(({select_image_candidate:'이미지 후보 적용 전',scene_edit:'장면 설정 수정 전',before_restore:'버전 복원 직전'}[t.reason])||(t.before.video?'영상이 있는 이전 컷':'이미지·설정 저장본'))}</option>`).join('');$('restore-shot-take').disabled=!takes.length||busy();$('generate-shot-repair').disabled=busy()||readOnly()||!shot.image;$('check-shot-continuity').disabled=busy()||readOnly()||!shot.image;}
$('check-shot-continuity').onclick=attempt(async()=>{const id=$('shot-repair-dialog').dataset.shot;await api(`/api/projects/${project.id}/scenes/${id}/continuity-review`,{method:'POST',body:JSON.stringify({notes:$('continuity-notes').value})});project=await api(`/api/projects/${project.id}`);lastJSON='';render();toast('실제 컷의 연속성 검사를 시작했습니다.');});
$('generate-shot-repair').onclick=attempt(async()=>{const id=$('shot-repair-dialog').dataset.shot;await api(`/api/projects/${project.id}/scenes/${id}/repair`,{method:'POST',body:JSON.stringify({instruction:$('shot-repair-instruction').value,...($('shot-repair-final-state').value.trim()?{resultingVisualPrompt:$('shot-repair-final-state').value.trim()}:{}),motionPrompt:$('shot-repair-motion').value})});project=await api(`/api/projects/${project.id}`);$('shot-repair-dialog').close();candidateScene=id;sceneCandidateKey='';$('scene-candidate-dialog').showModal();render();toast('현재 이미지를 편집한 새 후보를 생성합니다.');});
$('restore-shot-take').onclick=attempt(async()=>{project=await api(`/api/projects/${project.id}/scenes/${$('shot-repair-dialog').dataset.shot}/takes/restore`,{method:'POST',body:JSON.stringify({takeId:$('shot-take-select').value})});previewKey='';sceneCandidateKey='';render();toast('이전 컷 버전과 프롬프트를 복원했습니다.');});

const bibleFields=['title','premise','worldRules','characters','locations','seasonArc','openQuestions'];
let bibleEditingRevision=0,bibleEditingSeries='',bibleConversationKey='';
function fillBible(b){for(const key of bibleFields)$('bible-'+key).value=b[key]||'';bibleEditingRevision=b.revision||0;bibleEditingSeries=b.seriesId;}
function renderSeriesBible(){
 $('open-series-bible').disabled=!project||readOnly();
 if(!$('series-bible-dialog').open)return;
 const b=project?.seriesBibleView;if(!b)return;
 $('bible-version').textContent=`설정집 v${b.revision} · 시즌 ${project.seasonNumber||1} · ${project.episodeNumber||1}화`+(b.revision!==bibleEditingRevision?' · 저장된 설정이 변경됐습니다. 닫았다 다시 열어 확인하세요.':'');
 const pending=(b.jobs||[]).find(j=>['queued','running'].includes(j.state));
 $('world-job-status').textContent=pending?.message||(b.jobs||[]).at(-1)?.message||'대화 원문과 변경안을 차곡차곡 보관합니다.';
 $('add-world-conversation').disabled=!!pending||busy();$('save-series-bible').disabled=!!pending||busy()||b.revision!==bibleEditingRevision;
 $('publish-series-cast').disabled=!!pending||busy()||!project.actors.length;
 $('import-series-cast').disabled=!!pending||busy()||!!project.scenes.length||!b.sharedCastCount;
 $('bible-cast-status').textContent=`공통 등록 캐릭터 ${b.sharedCastCount||0}명 · 설정집 저장 이력 ${(b.history||[]).length}개`;
 const signature=JSON.stringify([b.revision,b.conversations]);if(signature===bibleConversationKey)return;bibleConversationKey=signature;
 $('world-conversation-list').innerHTML=(b.conversations||[]).slice().reverse().map(c=>`<article class="world-record"><h4>${esc(new Date(c.createdAt*1000).toLocaleString())} · ${c.proposal?'변경안 준비됨':'원문 보관됨'}</h4><details><summary>대화 원문 보기</summary><pre>${esc(c.text)}</pre></details>${c.proposal?`<p><strong>변경 제안</strong></p><ul>${c.proposal.changes.map(x=>`<li>${esc(x)}</li>`).join('')}</ul><p><strong>충돌·확인 필요</strong></p><ul>${c.proposal.conflicts.map(x=>`<li>${esc(x)}</li>`).join('')||'<li>보고된 충돌 없음 · 직접 확인하세요.</li>'}</ul><details><summary>제안 설정집 전체 보기</summary><pre>${esc(JSON.stringify(c.proposal.bible,null,2))}</pre></details><button class="button secondary" data-use-world-proposal="${esc(c.id)}" ${c.basedOn!==b.revision?'disabled':''}>${c.basedOn!==b.revision?'이전 설정 기준 · 새 대화로 다시 비교':'변경안을 왼쪽에 불러오기'}</button><details><summary>회차 이야기 제안</summary><pre>${esc(c.proposal.episodeScenario)}</pre><button class="button secondary" data-review-world-episode="${esc(c.id)}">이 회차 이야기 수정본으로 검토</button></details>`:''}</article>`).join('')||'<p class="hint">아직 추가한 대화가 없습니다.</p>';
}
$('open-series-bible').onclick=()=>{const b=project?.seriesBibleView;if(!b)return;fillBible(b);bibleConversationKey='';$('world-conversation').value='';$('series-bible-dialog').showModal();renderSeriesBible();};
$('close-series-bible').onclick=()=>$('series-bible-dialog').close();
$('save-series-bible').onclick=attempt(async()=>{const payload={revision:bibleEditingRevision};for(const key of bibleFields)payload[key]=$('bible-'+key).value;project=await api(`/api/projects/${project.id}/series-bible`,{method:'PUT',body:JSON.stringify(payload)});fillBible(project.seriesBibleView);render();toast('공통 설정을 저장했습니다. 기존 회차·생성 결과는 보관합니다.');});
$('add-world-conversation').onclick=attempt(async()=>{const text=$('world-conversation').value.trim();if(text.length<10)throw new Error('대화 원문을 10자 이상 넣어 주세요.');$('add-world-conversation').disabled=true;try{const r=await api(`/api/projects/${project.id}/world-conversations`,{method:'POST',body:JSON.stringify({text})});project=r.project;$('world-conversation').value='';render();}finally{renderSeriesBible();}});
$('publish-series-cast').onclick=attempt(async()=>{project=await api(`/api/projects/${project.id}/shared-cast`,{method:'POST'});render();toast('다음 회차가 이어받을 공통 캐릭터 기준을 등록했습니다.');});
$('world-conversation-list').onclick=attempt(async e=>{const episodeButton=e.target.closest('[data-review-world-episode]');if(episodeButton){const c=project.seriesBibleView.conversations.find(x=>x.id===episodeButton.dataset.reviewWorldEpisode);$('revision-scenario').value=c.proposal.episodeScenario;$('series-bible-dialog').close();$('story-revision-dialog').showModal();return;}const button=e.target.closest('[data-use-world-proposal]');if(!button)return;const b=project.seriesBibleView;const c=b.conversations.find(x=>x.id===button.dataset.useWorldProposal);if(!c?.proposal||c.basedOn!==b.revision)throw new Error('설정집이 변경됐습니다. 새 대화로 다시 비교해 주세요.');fillBible({...c.proposal.bible,revision:b.revision,seriesId:b.seriesId});toast('변경안을 불러왔습니다. 내용을 검토·수정한 뒤 설정집을 저장하세요.');});

$('import-series-cast').onclick=attempt(async()=>{project=await api(`/api/projects/${project.id}/shared-cast/import`,{method:'POST'});render();toast('최신 공통 캐릭터와 이전 회차의 마지막 상황을 초안에 불러왔습니다.');});
