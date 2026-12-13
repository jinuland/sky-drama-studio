const id = new URLSearchParams(location.search).get('project') || '';
const esc = value => String(value ?? '').replace(/[&<>"']/g, x => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const media = name => (id?'/api/projects/'+encodeURIComponent(id)+'/media/':'/api/study/media/')+encodeURIComponent(name);
const picture = name => name ? '<img loading="lazy" src="'+media(name)+'" alt="생성 결과">' : '';
const movie = (name,subtitles) => '<video controls preload="metadata" playsinline src="'+media(name)+'">'+(subtitles?'<track kind="subtitles" srclang="ko" label="한국어" default src="'+media(subtitles)+'">':'')+'</video>';
const audio = name => '<audio controls preload="none" src="'+media(name)+'"></audio>';
const detail = data => '<details><summary>측정·입력 근거</summary><pre>'+esc(JSON.stringify(data,null,2))+'</pre></details>';
function imageSection(p, phase, title) {
 const results=p.studyResults?.[phase];
 if(!results)return '';
 return '<h2>'+title+'</h2><div class="grid">'+results.reports.map(r => '<section class="card"><h3>'+esc(r.model?.repo || r.modelKey)+'</h3>'+
 (r.cases||[]).map((c,i) => picture(c.image)+'<p>사례 '+(i+1)+' · 생성 '+esc(c.generationSeconds)+'초</p>').join('')+
 '<p>로딩 '+esc(r.timings?.loadSeconds ?? '미측정')+'초 · 전체 프로세스 '+esc(r.processSeconds)+'초</p>'+
 detail(r)+'</section>').join('')+'</div>';
}
async function load() {
 if(id&&!/^[a-f0-9]{32}$/.test(id))throw Error('프로젝트 링크를 확인해 주세요.');
 const response=await fetch(id?'/api/projects/'+id:'/api/study',{cache:'no-store'});
 if(!response.ok)throw Error('이 프로젝트를 생성한 브라우저 세션에서 열어 주세요. 다른 세션에서는 결과를 볼 수 없습니다.');
 const p=await response.json();
 document.getElementById('title').textContent=p.title+' · 모델 비교';
 document.getElementById('editor').href='/?project='+p.id;
 const active=(p.jobs||[]).find(j=>j.state==='running'||j.state==='queued');
 document.getElementById('status').textContent=active?active.message:'저장된 생성 결과입니다. 점수는 자동 측정과 보조자 시각 검토를 구분해 표시합니다.';
 let html='';
 if(p.export?.video)html+='<section id="hero" class="card"><h2>완성 드라마</h2>'+movie(p.export.video,p.export.webSubtitles)+'<p><a href="'+media(p.export.video)+'" download>MP4 내려받기</a> · <a href="'+media(p.export.subtitles)+'" download>대사 자막 내려받기</a></p></section>';
 if(p.studyUpscaleExample)html+='<section class="card"><h2>선택 장면 · AI 업스케일 720p</h2>'+movie(p.studyUpscaleExample.video)+'<p>AI 초해상도 결과에서 만든 1280×720 버전입니다. 본편 원본과 별도로 보관하며, 원래 720p로 생성된 영상이 아닙니다.</p>'+detail(p.studyUpscaleExample)+'</section>';
 if(p.studySelection) {
  html+='<h2>선정 결과</h2><div class="card"><p>캐릭터·장면: Qwen Image 2.1 · 음성: '+esc(p.productionVoiceModel)+'</p><p class="muted">이미지 점수는 사전 기준의 0~4점 보조자 시각 검토입니다. 음성 점수는 ASR·화자 특징·신호·길이의 자동 과제 점수입니다. 청취 MOS 또는 동일성 확률이 아닙니다.</p><table><tr><th>이미지 모델</th><th>시각 검토 / 100</th></tr>'+
  Object.entries(p.studySelection.imageVisualReview?.modelMeans||{}).map(([k,v])=>'<tr><td>'+esc(k)+'</td><td>'+esc(v)+'</td></tr>').join('')+'</table>'+
  '<table><tr><th>음성 모델</th><th>과제 점수 / 100</th><th>네 문장 기준</th></tr>'+
  (p.studySelection.voiceRanking||[]).map(r=>'<tr><td>'+esc(r.modelKey)+'</td><td>'+esc(r.score)+'</td><td>'+esc(r.eligible?'통과':'검토 필요')+'</td></tr>').join('')+'</table>'+detail(p.studySelection)+'</div>';
 }
 html+=imageSection(p,'casting','01 · 원작을 옮긴 캐릭터 후보')+imageSection(p,'images','02 · 같은 배우, 네 가지 장면');
 const voices=p.studyResults?.voices;
 if(voices)html+='<h2>03 · 같은 배우의 네 대사</h2><p>Qwen은 모델·참조 조건을 재사용한 실행입니다. Fish는 현재 CLI에서 문장마다 모델을 다시 올리므로 전체 프로세스 시간을 순수 합성 시간과 구분합니다.</p><div class="grid">'+voices.reports.map(r=>'<section class="card"><h3>'+esc(r.model?.repo)+'</h3>'+
 (r.cases||[]).map(c=>{const m=voices.metrics?.cases?.find(x=>x.audio===c.audio)||{};return '<label>'+esc(c.text)+'</label>'+audio(c.audio)+'<p>생성 '+esc(c.synthesisSeconds ?? c.secondsIncludingLoad)+'초 '+(c.synthesisSeconds===undefined?'(로딩 포함)':'(로딩 제외)')+' · CER '+esc(m.normalizedKoreanCER===undefined?'미측정':(m.normalizedKoreanCER*100).toFixed(1)+'%')+' · 화자 특징 '+esc(m.speakerCosine)+'</p>';}).join('')+detail(r)+'</section>').join('')+'</div>';
 if(p.studyVideoComparison)html+='<h2>영상 과제 점수</h2><div class="card"><table><tr><th>모델</th><th>시각 검토 / 100</th><th>전체 작업 시간</th><th>채택 기준</th></tr>'+p.studyVideoComparison.cases.map(r=>'<tr><td>'+esc(r.model)+'</td><td>'+esc(r.score)+'</td><td>'+esc(r.wholeJobSeconds)+'초</td><td>'+esc(r.eligible?'통과':'연속성 실패')+'</td></tr>').join('')+'</table>'+detail(p.studyVideoComparison)+'</div>';
 if(p.studyVideoBaseline)html+='<h2>04 · 같은 시작 장면의 영상 비교</h2><p>Kandinsky는 시작 이미지 기반 무음 경로, FastH3는 배우 이미지·장면 이미지·음성 참조를 받는 경로입니다. 입력 능력이 같은 조건의 순수 모델 순위가 아닙니다.</p><div class="grid"><section class="card"><h3>Kandinsky 6 Pro distill · 무음</h3>'+movie(p.studyVideoBaseline.video)+detail(p.studyVideoBaseline)+'</section>'+
 (p.scenes.find(s=>s.id==='s3')?.dubbedVideo?'<section class="card"><h3>FastH3 Omni · 실제 생성 음성 포함</h3>'+movie(p.scenes.find(s=>s.id==='s3').dubbedVideo)+detail(p.scenes.find(s=>s.id==='s3').dubVoiceCheck)+'</section>':'')+'</div>';
 if(p.scenes.some(s=>s.dubbedVideo))html+='<h2>05 · 채택한 컷과 실제 MP4 음성 검사</h2><div class="grid">'+p.scenes.filter(s=>s.dubbedVideo).map(s=>'<section class="card"><h3>'+esc(s.title)+'</h3>'+movie(s.dubbedVideo)+'<p>'+esc(s.dialogue)+'</p>'+detail({video:s.videoMeta,voice:s.dubVoiceCheck,visual:s.productionReview})+'</section>').join('')+'</div>';
 html+='<h2>시험 설계와 범위</h2><div class="card">'+detail(p.studyPlan)+'</div>';
 document.getElementById('content').innerHTML=html;
}
document.getElementById('refresh').addEventListener('click',()=>load().catch(showError));
function showError(e){document.getElementById('status').textContent=e.message;}
load().catch(showError);
