import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const source=readFileSync(new URL('../public/drama/studio.js',import.meta.url),'utf8').replace(/^init\(\);\s*$/m, '\n');
function studio({saved=null,search='',responses={},sceneActors=[]}={}){
 const nodes=new Map(), calls=[],requests=[],listeners={};
 const element=id=>{
  if(!nodes.has(id))nodes.set(id,{innerHTML:'EMPTY',textContent:'',value:'quality',hidden:false,disabled:false,dataset:{},style:{setProperty(){}},showModal(){this.open=true;},close(){this.open=false;},focus(){},reset(){},classList:{toggle(){},add(){},remove(){}},setAttribute(){},querySelector(){return null;},options:[{},{}]});
  return nodes.get(id);
 };
 const context=vm.createContext({document:{body:element('body'),getElementById:element,querySelectorAll:selector=>selector==='[data-scene-actor]'?sceneActors:[],addEventListener(type,fn){listeners[type]=fn;}},localStorage:{getItem:()=>saved,setItem(){},removeItem(){}},location:{search},history:{replaceState(){}},URLSearchParams,setInterval(){},setTimeout(){},clearTimeout(){},Blob,window:{},fetch:async (path,options={})=>{calls.push(path);requests.push({path,...options});return {ok:true,json:async()=>structuredClone(responses[path]||{})};}});
 vm.runInContext(source,context);
 return {nodes,calls,requests,click:e=>listeners.click(e),run:s=>vm.runInContext(s,context)};
}

test('planned first scene replaces the earlier empty-project preview',()=>{
 const ui=studio();
 ui.run("project={id:'p',actors:[],scenes:[]}; renderPreview();");
 assert.equal(ui.nodes.get('preview').innerHTML,'EMPTY');
 ui.run("project.scenes=[{id:'s1',status:'draft'}]; renderPreview();");
 assert.match(ui.nodes.get('preview').innerHTML,/시나리오가 준비되었습니다/);
 ui.run("project.scenes[0].status='imaging'; renderPreview();");
 assert.match(ui.nodes.get('preview').innerHTML,/이미지를 생성하고 있습니다/);
});

test('new route resumes the saved project after refresh',async()=>{
 const p={id:'saved-project',title:'파랑의 탄생',scenario:'박사가 슬라임을 만든다.',genre:'휴먼 드라마',actors:[],scenes:[],jobs:[]};
 const ui=studio({saved:p.id,search:'?new=1',responses:{'/api/health':{ready:true,models:{}},'/api/showcase':{project:null},['/api/projects/'+p.id]:p}});
 await ui.run('init()');
 assert.ok(ui.calls.includes('/api/projects/'+p.id));
 assert.equal(ui.run('project.id'),p.id);
});

test('the next action distinguishes script, images and video',()=>{
 const ui=studio();
 ui.run("project={id:'p',actors:[],scenes:[{id:'s1'}],jobs:[]}");
 assert.equal(ui.run('nextStep().kind'),'storyboard');
 ui.run("project.scenes[0].image='frame.png'");
 assert.equal(ui.run('nextStep().kind'),'video');
 ui.run("project.scenes[0].video='motion.mp4';project.scenes[0].dialogue='여기 있어.'");
 assert.equal(ui.run('nextStep().kind'),'dub');
});

test('a linked trial project opens without replacing a different saved story',async()=>{
 const p={id:'animation-trial',title:'애니메이션 시험',scenario:'박사가 슬라임을 안는다.',genre:'휴먼 드라마',actors:[],scenes:[],jobs:[]};
 const ui=studio({saved:'original-story',search:'?project=animation-trial',responses:{'/api/health':{ready:true,models:{}},'/api/showcase':{project:null},'/api/projects/animation-trial':p}});
 await ui.run('init()');
 assert.equal(ui.run('project.id'),p.id);
 assert.ok(!ui.calls.includes('/api/projects/original-story'));
});


test('project library searches title, intro and story and escapes card content',()=>{
 const ui=studio();
 ui.run(`projects=[{id:'a',title:'<script>파랑</script>',description:'원작 배우',scenario:'탄생',createdAt:1,scenes:[{image:'frame.png',video:'clip.mp4'}]},{id:'b',title:'다른 이야기',scenario:'기차',createdAt:2,scenes:[]}];`);
 ui.nodes.get('project-search').value='원작';ui.nodes.get('project-sort').value='recent';ui.run('renderProjects()');
 assert.match(ui.nodes.get('project-list').innerHTML,/&lt;script&gt;/);
 assert.doesNotMatch(ui.nodes.get('project-list').innerHTML,/<script>/);
 assert.match(ui.nodes.get('project-list').innerHTML,/frame.png/);
 assert.match(ui.nodes.get('project-list').innerHTML,/영상 1\/1/);
 assert.equal(ui.run('filteredProjects().length'),1);
 ui.nodes.get('project-search').value='없음';ui.run('renderProjects()');
 assert.match(ui.nodes.get('project-list').innerHTML,/검색 결과가 없습니다/);
});

test('project library sorts by metadata changes or title without losing older projects',()=>{
 const ui=studio();
 ui.run("projects=[{id:'a',title:'가',createdAt:1,updatedAt:5},{id:'b',title:'나',createdAt:2}]");
 ui.nodes.get('project-search').value='';ui.nodes.get('project-sort').value='recent';
 assert.equal(ui.run('filteredProjects()[0].id'),'a');
 ui.nodes.get('project-sort').value='created';assert.equal(ui.run('filteredProjects()[0].id'),'b');
 ui.nodes.get('project-sort').value='title';assert.equal(ui.run('filteredProjects()[0].id'),'a');
});


test('editing project metadata saves and updates both library and active title',async()=>{
 const p={id:'p',title:'이전 제목',description:'',scenario:'슬라임 탄생',actors:[],scenes:[],jobs:[]};
 const updated={...p,title:'새 제목',description:'원작 외형 유지'};
 const ui=studio({responses:{'/api/projects/p':updated}});
 ui.run(`project=${JSON.stringify(p)};projects=[project];openProjectEdit(project);`);
 ui.nodes.get('project-name').value='  새 제목  ';
 ui.nodes.get('project-intro').value='원작 외형 유지';
 ui.nodes.get('project-search').value='';ui.nodes.get('project-sort').value='recent';
 await ui.nodes.get('project-edit-form').onsubmit({preventDefault(){}});
 assert.equal(ui.run('project.title'),'새 제목');
 assert.equal(ui.run('projects[0].description'),'원작 외형 유지');
 assert.equal(ui.nodes.get('project-title').textContent,'새 제목');
 assert.equal(ui.nodes.get('project-edit-dialog').open,false);
 assert.equal(ui.nodes.get('save-project').disabled,false);
 assert.match(ui.nodes.get('project-list').innerHTML,/새 제목/);
});

test('expanded story renders actual scene count and minute-long timeline',()=>{
 const ui=studio();
 ui.run("project={id:'p',actors:[],scenes:Array.from({length:13},(_,i)=>({id:'s'+(i+1),title:'장면',duration:5,actorIds:[]})),jobs:[]};selected='s13';render();");
 assert.equal(ui.nodes.get('scene-count').textContent,'13개 장면 · 65초');
 assert.equal(ui.nodes.get('time-total').textContent,'00:00 / 01:05');
 assert.match(ui.nodes.get('timeline-status').textContent,/0\/13/);
 assert.equal(ui.nodes.get('preview-label').textContent,'SCENE 13');
 assert.match(ui.nodes.get('timeline-ruler').innerHTML,/65초/);
 assert.equal(ui.nodes.get('continue-scene').disabled,true);
});

test('adding a continuation selects the inserted shot and shows its last-frame keyframe',async()=>{
 const first={id:'s1',title:'탄생',duration:5,actorIds:[],video:'first.mp4',image:'first.png'};
 const added={id:'s5',title:'이어지는 행동',duration:5,actorIds:[],image:'continuation.png',continuity:{sourceSceneId:'s1'}};
 const p={id:'p',actors:[],scenes:[first],jobs:[]};
 const updated={...p,scenes:[first,added],addedSceneId:'s5'};
 const ui=studio({responses:{'/api/projects/p/scenes':updated}});
 ui.run(`project=${JSON.stringify(p)};selected='s1';`);
 ui.nodes.get('add-scene').onclick();
 assert.equal(ui.nodes.get('add-scene-continuation').checked,true);
 ui.nodes.get('add-scene-title').value=added.title;
 ui.nodes.get('add-scene-description').value='박사가 슬라임을 안는다.';
 await ui.nodes.get('add-scene-form').onsubmit({preventDefault(){}});
 assert.equal(ui.run('selected'),'s5');
 assert.equal(ui.nodes.get('add-scene-dialog').open,false);
 assert.match(ui.nodes.get('preview').innerHTML,/continuation.png/);
 assert.equal(ui.nodes.get('preview-label').textContent,'SCENE 02');
 assert.equal(ui.nodes.get('continue-scene').disabled,false);
 assert.match(ui.nodes.get('continuity-note').textContent,/마지막 프레임/);
});


test('shared demo library explains cookie-free access',()=>{
 const ui=studio();ui.run("showAccessMode('shared')");
 assert.equal(ui.nodes.get('library-title').textContent,'프로젝트 · 공용 데모');
 assert.match(ui.nodes.get('library-note').textContent,/로그인 없이/);
 assert.equal(ui.nodes.get('projects-top').textContent,'▦ 프로젝트');
 ui.run("showAccessMode('private')");
 assert.equal(ui.nodes.get('library-title').textContent,'내 프로젝트');
});


test('scene 4 generation remains available while scene 3 runs and duplicates stay disabled',()=>{
 const ui=studio();
 ui.run("project={id:'p',castLocked:true,actors:[],scenes:[{id:'s3',title:'세 번째',duration:5,actorIds:[],image:'s3.png'},{id:'s4',title:'네 번째',duration:5,actorIds:[],image:'s4.png'}],jobs:[{id:'j3',kind:'image',target:'s3',state:'running'}]};selected='s4';render();");
 assert.equal(ui.nodes.get('regenerate').disabled,false);
 assert.equal(ui.nodes.get('scene-video').disabled,false);
 assert.equal(ui.nodes.get('director-suggest').disabled,false);
 assert.equal(ui.nodes.get('save-scene').disabled,true);
 assert.equal(ui.nodes.get('all-video').disabled,true);
 assert.match(ui.nodes.get('queue-list').innerHTML,/실행 중/);
 ui.run("project.jobs.push({id:'j4',kind:'video',target:'s4',state:'queued'});render();");
 assert.equal(ui.nodes.get('scene-video').disabled,true);
 assert.match(ui.nodes.get('queue-list').innerHTML,/대기 중/);
 assert.equal(ui.run("requestBusy('image','s4')"),true);
 ui.run("project.jobs=[{id:'global',kind:'storyboard',target:'',state:'running'}];render();");
 assert.equal(ui.nodes.get('regenerate').disabled,false); // Opening the gallery is read-only.
 assert.equal(ui.nodes.get('scene-video').disabled,true);
});

test('an in-flight submit locks its own scene without locking another scene',()=>{
 const ui=studio();ui.run("project={id:'p',scenes:[],jobs:[]};selected='s4';submitting.set('p:image:s3',{projectId:'p',kind:'image',target:'s3',state:'submitting'});");
 assert.equal(ui.run("sceneBusy('s3')"),true);
 assert.equal(ui.run("sceneBusy('s4')"),false);
 assert.equal(ui.run("requestBusy('export')"),true);
});

test('scene image candidate gallery keeps current image and displays random choices',async()=>{
 const ui=studio();
 ui.run("project={id:'p',castLocked:true,actors:[],scenes:[{id:'s3',title:'연구실',duration:5,actorIds:[],image:'current.png',seed:100,camera:'push',visualPrompt:'A laboratory',motionPrompt:'Slow movement',description:'연구실 장면',dialogue:'',imageCandidates:[{id:'c1',image:'choice.png',seed:98765,selectable:true,imageCheck:{status:'review'}}]}],jobs:[]};selected='s3';");
 ui.run('render()');await ui.nodes.get('regenerate').onclick();
 assert.equal(ui.nodes.get('scene-candidate-dialog').open,true);
 assert.match(ui.nodes.get('scene-candidate-grid').innerHTML,/current.png/);
 assert.match(ui.nodes.get('scene-candidate-grid').innerHTML,/choice.png/);
 assert.match(ui.nodes.get('scene-candidate-grid').innerHTML,/98765/);
 assert.match(ui.nodes.get('scene-candidate-grid').innerHTML,/이 이미지 사용/);
 assert.equal(ui.run('project.scenes[0].image'),'current.png');
 ui.run("project.jobs.push({id:'j',kind:'image_candidates',target:'s3',state:'queued'});renderSceneCandidates();");
 assert.equal(ui.nodes.get('generate-scene-candidates').disabled,true);
 assert.match(ui.nodes.get('scene-candidate-progress').textContent,/대기 중/);
 assert.equal(ui.run("requestBusy('image_candidates','s4')"),false);
});


test('human prompt is saved verbatim and cast choices support more than two actors',async()=>{
 const actors=['a1','a2','a3'].map((id,i)=>({id,name:['은서','도윤','지민'][i],role:i===2?'lead':'supporting',kind:'human'}));
 const s={id:'s1',title:'연구실',description:'연구실 장면',duration:5,camera:'push',shotSize:'wide',angle:'side',actorIds:['a1','a2','a3'],visualPrompt:'Original scene',motionPrompt:'Slow movement',dialogue:''};
 const text='  A scientist carries a red envelope.\n'.repeat(100);
 const updated={id:'p',actors,scenes:[{...s,visualPrompt:text,promptMode:'direct',framingMode:'prompt',negativePrompt:''}],jobs:[]};
 const ui=studio({sceneActors:actors.map(a=>({dataset:{sceneActor:a.id},checked:true})),responses:{'/api/projects/p/scenes/s1':updated}});
 ui.run(`project=${JSON.stringify({id:'p',actors,scenes:[s],jobs:[]})};selected='s1';render();`);
 assert.match(ui.nodes.get('actors').innerHTML,/지민/);
 assert.match(ui.nodes.get('actors').innerHTML,/data-actor-role="a3"/);
 assert.match(ui.nodes.get('scene-cast').innerHTML,/data-scene-actor="a3" checked/);
 ui.nodes.get('visual').value=text;ui.nodes.get('prompt-mode').value='direct';ui.nodes.get('prompt-mode').onchange();
 await ui.run('saveSceneDraft()');
 const body=JSON.parse(ui.requests[0].body);
 assert.equal(body.visualPrompt,text);assert.equal(body.promptMode,'direct');assert.equal(body.framingMode,'prompt');
 assert.deepEqual(body.actorIds,['a1','a2','a3']);
});

test('opening a prompt preview does not reorder unchanged cast or save a draft',async()=>{
 const actors=[{id:'a1',name:'은서',kind:'human'},{id:'a2',name:'도윤',kind:'human'}];
 const s={id:'s1',title:'연구실',description:'원래 장면',duration:5,camera:'push',shotSize:'wide',angle:'side',actorIds:['a2','a1'],visualPrompt:'An unchanged scene',motionPrompt:'Slow movement',dialogue:''};
 const ui=studio({sceneActors:actors.map(a=>({dataset:{sceneActor:a.id},checked:true}))});
 ui.run(`project=${JSON.stringify({id:'p',actors,scenes:[s],jobs:[]})};selected='s1';render();`);
 await ui.run('saveSceneDraft()');
 assert.equal(ui.requests.length,0);
 assert.deepEqual(Array.from(ui.run('sceneDraft().actorIds')),['a2','a1']);
});

test('H3 no longer rejects a shot solely for multiple or nonhuman characters',()=>{
 const ui=studio();ui.nodes.get('generation-route').value='minimax_h3';
 ui.run("project={actors:[{id:'a',kind:'creature'},{id:'b',kind:'creature'}],scenes:[{id:'s1',actorIds:['a','b']}]};");
 assert.equal(ui.run('showRouteHelp(project.scenes)'),false);
 assert.equal(ui.nodes.get('route-help').hidden,true);
});

test('scenario step opens a revision editor and keeps the original project',async()=>{
 const p={id:'old',title:'연구실 이야기',scenario:'두 연구원이 파란 열쇠를 찾는다.',genre:'휴먼 드라마',actors:[],scenes:[{id:'s1'}],jobs:[]};
 const revised={...p,id:'new',parentProjectId:'old',scenes:[],scenario:'두 연구원이 옥상에서 빨간 봉투를 찾는다.'};
 const ui=studio({responses:{'/api/projects/old/revisions':revised}});
 ui.run(`project=${JSON.stringify(p)};document.getElementById('edit-story-step').onclick()`);
 assert.equal(ui.nodes.get('story-revision-dialog').open,true);
 assert.equal(ui.nodes.get('revision-scenario').value,p.scenario);
 ui.nodes.get('revision-scenario').value=revised.scenario;
 await ui.run("document.getElementById('save-story-revision').onclick()");
 assert.equal(ui.run('project.id'),'new');assert.equal(ui.run('project.parentProjectId'),'old');
 assert.equal(ui.nodes.get('scenario').disabled,false);
 assert.ok(ui.requests.some(r=>r.path==='/api/projects/old/revisions'));
 assert.ok(!ui.requests.some(r=>r.path.includes('/generate')));
});


test('silent establishing shots do not require an actor voice before export',()=>{
 const ui=studio();ui.run("project={id:'p',actors:[],scenes:[{id:'s1',duration:5,image:'i.png',video:'v.mp4',dialogue:''}],jobs:[]};render();");
 assert.equal(ui.run('nextStep().kind'),'export');assert.equal(ui.nodes.get('export').disabled,false);
});

test('preproduction shows cast and coverage before any images are generated',()=>{
 const ui=studio();ui.run("project={id:'p',targetDuration:60,actors:[{id:'a',name:'지민',role:'lead',description:'성인 연구원',voiceDescription:'차분한 저음'}],scenes:[{id:'s1',title:'연구실 도입',duration:5,editDuration:3,actorIds:[],shotPurpose:'establishing',description:'빈 연구실을 보여 준다.',dramaticBeat:'사건의 공간 소개',continuityNote:'같은 새벽',shotSize:'wide',camera:'locked',dialogue:''}],jobs:[]};render();");
 assert.equal(ui.nodes.get('shooting-plan').hidden,false);assert.equal(ui.nodes.get('shooting-plan').open,true);
 assert.match(ui.nodes.get('cast-proposals').innerHTML,/차분한 저음/);assert.match(ui.nodes.get('shooting-plan-rows').innerHTML,/공간 도입/);assert.match(ui.nodes.get('shooting-plan-rows').innerHTML,/인물 없는 배경/);assert.match(ui.nodes.get('shooting-plan-note').textContent,/3.00초/);
});

test('individual clip review can switch between native and voice-replaced media',()=>{
 const ui=studio();ui.run("project={id:'p',actors:[],scenes:[{id:'s1',title:'보고',duration:5,actorIds:[],video:'native.mp4',dubbedVideo:'fixed.mp4',videoMeta:{nativeVoiceCheck:{transcript:'보고. 보고.'}},dubVoiceCheck:{transcript:'보고.'},dubMeta:{audioMode:'locked_clone'},dialogue:'보고.'}],jobs:[]};view='video';renderPreview();");
 assert.match(ui.nodes.get('preview').innerHTML,/fixed.mp4/);assert.match(ui.nodes.get('clip-audit').innerHTML,/보고. 보고./);
 ui.nodes.get('clip-source').value='native';ui.run("document.getElementById('clip-source').onchange()");assert.match(ui.nodes.get('preview').innerHTML,/native.mp4/);
});

test('a finished film opens in review and can return to a specific cut workspace',()=>{
 const ui=studio();ui.run("project={id:'p',actors:[],export:{video:'movie.mp4',duration:5,isDraft:true},scenes:[{id:'s1',title:'보고',duration:5,actorIds:[],video:'clip.mp4',dialogue:''}],jobs:[]};render();");
 assert.equal(ui.run('workspaceMode'),'review');assert.match(ui.nodes.get('master-player').innerHTML,/movie.mp4/);
 ui.run("setWorkspaceMode('cuts')");assert.equal(ui.run('workspaceMode'),'cuts');assert.equal(ui.nodes.get('master-review').hidden,true);
});


test('a planned cut can create its first image without a hidden cast-lock prerequisite',()=>{
 const ui=studio();ui.run("project={id:'p',castLocked:false,actors:[{id:'a',portrait:'actor.png'}],scenes:[{id:'s1',title:'도입',duration:5,actorIds:[],dialogue:''}],jobs:[]};render();");
 assert.equal(ui.nodes.get('regenerate').disabled,false);
 assert.match(ui.nodes.get('regenerate').textContent,/이 컷 이미지 만들기/);
 ui.run("project.actors[0].portrait=null;render()");assert.equal(ui.nodes.get('regenerate').disabled,true);
});

test('locked library uses a single show or hide action and returns unlocked titles',()=>{
 const ui=studio();
 ui.nodes.get('project-search').value='';ui.nodes.get('project-sort').value='recent';
 ui.run("applyLibrary({accessMode:'account',projects:[],lockedCount:2,hiddenCount:2})");
 assert.match(ui.nodes.get('library-visibility').textContent,/전체 잠금 해제 \(2\)/);
 assert.equal(ui.nodes.get('vault-hide').hidden,true);
 ui.run("applyLibrary({accessMode:'account',projects:[{id:'night',title:'금지된 밤',protected:true,createdAt:1}],lockedCount:2,hiddenCount:0})");
 assert.match(ui.nodes.get('project-list').innerHTML,/금지된 밤/);
 assert.match(ui.nodes.get('project-list').innerHTML,/잠금 해제됨/);
 assert.doesNotMatch(ui.nodes.get('project-list').innerHTML,/data-hide-project/);
 assert.equal(ui.nodes.get('vault-show').hidden,true);
 assert.match(ui.nodes.get('library-visibility').textContent,/전체 다시 잠그기/);
 ui.run("applyLibrary({accessMode:'account',projects:[],lockedCount:2,hiddenCount:2})");
 assert.doesNotMatch(ui.nodes.get('project-list').innerHTML,/금지된 밤/);
});

test('show all asks only for account password and opens the resulting project library',async()=>{
 const data={accessMode:'account',projects:[{id:'night',title:'금지된 밤',protected:true,createdAt:1}],lockedCount:1,hiddenCount:0};
 const ui=studio({responses:{'/api/vault/visibility':data,'/api/projects':data}});
 ui.run("openLock(null,'show')");
 assert.equal(ui.nodes.get('lock-password').hidden,true);
 assert.equal(ui.nodes.get('lock-password').required,false);
 assert.equal(ui.nodes.get('lock-account-password').required,true);
 ui.nodes.get('lock-account-password').value='account-password';
 await ui.nodes.get('lock-form').onsubmit({preventDefault(){},submitter:{disabled:false}});
 assert.equal(JSON.parse(ui.requests[0].body).action,'show');
 assert.equal(ui.nodes.get('project-dialog').open,true);
 assert.match(ui.nodes.get('project-list').innerHTML,/금지된 밤/);
 ui.run("openLock('night','hide')");
 assert.equal(ui.nodes.get('lock-password').hidden,false);
 assert.equal(ui.nodes.get('lock-password').required,true);
});

test('hide all clears protected cards and keeps an unrelated active story',async()=>{
 const ui=studio({responses:{'/api/vault/visibility':{accessMode:'account',projects:[],lockedCount:2,hiddenCount:2}}});
 ui.run("project={id:'other',title:'다른 이야기',actors:[],scenes:[]}; projects=[{id:'night',title:'금지된 밤'}]");
 await ui.run('hideLockedProjects()');
 assert.equal(JSON.parse(ui.requests[0].body).action,'hide');
 assert.equal(ui.run('project.id'),'other');
 assert.doesNotMatch(ui.nodes.get('project-list').innerHTML,/금지된 밤/);
});

test('deletion preview lists every episode and requires the exact title before submitting',async()=>{
 const preview={title:'지울 이야기',projects:[{id:'p',title:'지울 이야기'},{id:'p2',title:'지울 이야기 · 2편'}],fileCount:12,bytes:1048576,cloud:true,busy:false};
 const ui=studio({responses:{'/api/projects/p/deletion':preview,'/api/projects/p':{deletedIds:['p','p2']},'/api/projects':{projects:[],accessMode:'account'}}});
 await ui.run("openDeleteProject('p')");
 assert.match(ui.nodes.get('delete-summary').textContent,/12개/);
 assert.match(ui.nodes.get('delete-summary').textContent,/S3/);
 assert.match(ui.nodes.get('delete-projects').innerHTML,/2편/);
 ui.nodes.get('delete-confirm').value='지울';ui.nodes.get('delete-confirm').oninput();
 assert.equal(ui.nodes.get('delete-submit').disabled,true);
 await ui.nodes.get('delete-form').onsubmit({preventDefault(){}});assert.equal(ui.requests.length,1);
 ui.nodes.get('delete-confirm').value=preview.title;ui.nodes.get('delete-confirm').oninput();
 assert.equal(ui.nodes.get('delete-submit').disabled,false);
 await ui.nodes.get('delete-form').onsubmit({preventDefault(){}});
 const request=ui.requests.find(r=>r.method==='DELETE');
 assert.deepEqual(JSON.parse(request.body),{confirmTitle:preview.title,projectIds:['p','p2']});
 assert.equal(ui.nodes.get('delete-dialog').open,false);
});

test('an active generation disables deletion even after entering the matching title',async()=>{
 const ui=studio({responses:{'/api/projects/p/deletion':{title:'작업 중',projects:[{id:'p',title:'작업 중'}],fileCount:1,bytes:0,busy:true}}});
 await ui.run("openDeleteProject('p')");ui.nodes.get('delete-confirm').value='작업 중';ui.nodes.get('delete-confirm').oninput();
 assert.equal(ui.nodes.get('delete-submit').disabled,true);
 await ui.nodes.get('delete-form').onsubmit({preventDefault(){}});
 assert.ok(!ui.requests.some(r=>r.method==='DELETE'));
});


test('another actor can request image and voice candidates while the first actor waits',()=>{
 const ui=studio();ui.run("project={id:'p',actors:[{id:'a',name:'은서',kind:'human'},{id:'b',name:'도윤',kind:'human'}],scenes:[],jobs:[{kind:'voice_candidate',target:'a',state:'queued',message:'대기 중'}]};editingActor='b';renderCharacterDialog();voiceCandidateActor='b';renderVoiceCandidates();");
 assert.equal(ui.nodes.get('generate-character').disabled,false);assert.equal(ui.nodes.get('voice-candidate-generate').disabled,false);
 ui.run("editingActor='a';renderCharacterDialog();voiceCandidateActor='a';renderVoiceCandidates()");
 assert.equal(ui.nodes.get('generate-character').disabled,true);assert.equal(ui.nodes.get('voice-candidate-generate').disabled,true);assert.equal(ui.nodes.get('voice-candidate-status').textContent,'대기 중');
});


test('shooting helper builds a contextual request without modifying the shot or sending generation',()=>{
 const ui=studio();ui.run("project={id:'p',actors:[],scenes:[{id:'s1',description:'비 오는 역에서 재회한다.',dialogue:'다시 만났네요.'}],jobs:[]};selected='s1';");
 ui.run("$('shooting-recipe').value='conversation';$('shooting-intent').value='우산 너머 측면으로';");
 ui.nodes.get('shooting-build').onclick();
 const request=ui.nodes.get('director-request').value;
 assert.match(request,/우산 너머 측면으로/);assert.match(request,/비 오는 역에서 재회/);assert.match(request,/인원수를 임의로 줄이지/);assert.match(request,/대사 원문/);
 assert.equal(ui.run('scene().dialogue'),'다시 만났네요.');assert.equal(ui.requests.length,0);
});

test('shooting helper cannot change requests in a read-only project',()=>{
 const ui=studio();ui.run("project={id:'p',readOnly:true,actors:[],scenes:[{id:'s1'}],jobs:[]};selected='s1';");
 ui.run("$('director-request').value='기존 요청'");ui.nodes.get('shooting-build').onclick();
 assert.equal(ui.nodes.get('director-request').value,'기존 요청');
});

test('repair queue response cannot replace the active project with a job identifier',async()=>{
 const p={id:'p',actors:[],scenes:[{id:'s1',image:'old.png',motionPrompt:'Hold one umbrella.'}],jobs:[{id:'j',kind:'image_repair',target:'s1',state:'queued'}]};
 const ui=studio({responses:{'/api/projects/p/scenes/s1/repair':{jobId:'j'},'/api/projects/p':p}});
 ui.run(`project=${JSON.stringify(p)}; render=()=>{}; $('shot-repair-dialog').dataset.shot='s1'; $('shot-repair-instruction').value='Remove the duplicate umbrella.'; $('shot-repair-motion').value='Hold one umbrella.';`);
 await ui.nodes.get('generate-shot-repair').onclick();assert.equal(ui.run('project.id'),'p');assert.equal(ui.run('project.scenes[0].image'),'old.png');assert.equal(ui.run('candidateScene'),'s1');assert.equal(ui.nodes.get('scene-candidate-dialog').open,true);
});

test('silent cut preview selects speech-free media and keeps native audio explicitly labeled',()=>{
 const ui=studio();ui.run("project={id:'p',actors:[],scenes:[{id:'s1',title:'빈 역',image:'station.png',video:'native.mp4',dubbedVideo:'rain-only.mp4',dialogue:'',dubMeta:{audioMode:'speech_free_ambience'}}]};selected='s1';view='video';clipVersion='final';renderPreview();");
 assert.match(ui.nodes.get('preview').innerHTML,/rain-only.mp4/);assert.match(ui.nodes.get('clip-warning').textContent,/원본 음성을 제외/);
 ui.run("clipVersion='native';renderPreview()");assert.match(ui.nodes.get('preview').innerHTML,/native.mp4/);assert.match(ui.nodes.get('clip-warning').textContent,/무대사 지시를 어긴 발화/);
});

test('shot continuity edits survive background rendering and are sent separately from original prompts',()=>{
 const ui=studio();ui.run("health={ready:true,models:{},shotContinuitySupport:true};project={id:'p',actors:[],scenes:[{id:'s1',duration:5,imageContinuity:'Man holds it.',motionContinuity:'No handoff.',visualPrompt:'Original image.',motionPrompt:'Original motion.'}],jobs:[]};selected='s1';render();");
 ui.nodes.get('image-continuity').value='The woman has empty hands.';ui.nodes.get('motion-continuity').value='The same right hand retains it.';
 ui.run('render()');assert.equal(ui.nodes.get('image-continuity').value,'The woman has empty hands.');assert.equal(ui.run('sceneDraft().imageContinuity'),'The woman has empty hands.');assert.equal(ui.run('sceneDraft().visualPrompt'),'Original image.');
});


test('explicit image selection applies once without a second native confirmation',async()=>{
 const path='/api/projects/p/scenes/s1/image-candidates/select';
 const updated={id:'p',actors:[],jobs:[],scenes:[{id:'s1',image:'new.png'}]};
 const ui=studio({responses:{[path]:updated}});
 ui.run("project={id:'p',actors:[],jobs:[],scenes:[{id:'s1',image:'old.png',video:'old.mp4',continuity:{}}]};candidateScene='s1';render=()=>{};window.confirm=()=>{throw new Error('Unexpected second confirmation');};");
 await ui.click({target:{closest:selector=>selector==='[data-select-scene-image]'?{dataset:{selectSceneImage:'candidate-new'}}:null}});
 assert.equal(ui.requests.filter(r=>r.path===path).length,1);
 assert.deepEqual(JSON.parse(ui.requests.find(r=>r.path===path).body),{candidateId:'candidate-new'});
 assert.equal(ui.run('project.scenes[0].image'),'new.png');
});

test('world editor preserves unsaved canon and raw dialogue across polling',()=>{
 const ui=studio();ui.run("project={id:'p',seasonNumber:1,episodeNumber:1,actors:[],scenes:[],jobs:[],seriesBibleView:{seriesId:'p',revision:1,title:'채소 월드',jobs:[],conversations:[],history:[]}};$('open-series-bible').onclick();");
 ui.run("$('bible-worldRules').value='사용자가 수정하는 규칙';$('world-conversation').value='아이와 나눈 새 대화';renderSeriesBible();");
 assert.equal(ui.nodes.get('bible-worldRules').value,'사용자가 수정하는 규칙');assert.equal(ui.nodes.get('world-conversation').value,'아이와 나눈 새 대화');
 ui.run('project.seriesBibleView.revision=2;renderSeriesBible()');assert.equal(ui.nodes.get('save-series-bible').disabled,true);
});

test('world proposals are escaped, stale proposals disabled and seasons visible',()=>{
 const ui=studio();ui.run(`project={id:'p',actors:[],scenes:[],jobs:[],episodes:[{id:'p',season:2,number:1,title:'시작'}],seriesBibleView:{seriesId:'p',revision:2,jobs:[],history:[],conversations:[{id:'c',createdAt:1,basedOn:1,text:'<script>x</script>',proposal:{changes:['<x>'],conflicts:[],bible:{},episodeScenario:'첫 편 제안'}}]}};$('open-series-bible').onclick();renderEpisodes();`);
 assert.match(ui.nodes.get('world-conversation-list').innerHTML,/&lt;script&gt;/);assert.match(ui.nodes.get('world-conversation-list').innerHTML,/이전 설정 기준/);assert.match(ui.nodes.get('episode-select').innerHTML,/시즌 2 · 1화/);
});

test('expanding a world draft keeps the same series instead of creating unrelated project',async()=>{
 const p={id:'world',seriesBible:{revision:1},actors:[{id:'potato'}],scenes:[],jobs:[]};
 const ui=studio({responses:{'/api/projects/world/scenario':p,'/api/projects/world':p}});
 ui.run("project="+JSON.stringify(p)+";health={ready:true};$('scenario').value='토요일의 장보기 이야기입니다.';");
 await ui.run("$('expand').onclick()");
 assert.ok(ui.requests.some(r=>r.path==='/api/projects/world/scenario'&&r.method==='PATCH'));
 assert.ok(!ui.requests.some(r=>r.path==='/api/projects'&&r.method==='POST'));
});

test('switching episodes restores inherited duration and aspect ratio',async()=>{
 const ui=studio();await ui.run("selectProject({id:'ep2',title:'다음 화',scenario:'후속 이야기',genre:'코미디',targetDuration:120,aspectRatio:'16:9',actors:[],scenes:[],jobs:[]})");
 assert.equal(ui.nodes.get('target-duration').value,'120');assert.equal(ui.nodes.get('aspect-ratio').value,'16:9');
});

test('verified Opus is preferred for world-based episodes while manual model choice persists',()=>{
 const ui=studio();ui.run("health={ready:true,bedrockPlanners:{bedrock_gpt_astra:{repo:'Astra',recommended:true},bedrock_opus46:{repo:'Opus'}}};project={id:'p',title:'채소 월드',genre:'코미디',scenario:'토요일',actors:[],scenes:[],jobs:[],seriesBibleView:{revision:1}};render()");
 assert.equal(ui.nodes.get('planner-model').value,'bedrock_opus46');
 ui.run("plannerChoice='bedrock_gpt_astra';plannerOptionsKey='';render()");assert.equal(ui.nodes.get('planner-model').value,'bedrock_gpt_astra');
});

test('long-shot comparison shows real runtime and leaves nonhuman face scoring blank',()=>{
 const ui=studio();ui.run("project={id:'p',scenes:[{id:'s1',title:'토요일'}],longShotComparison:{cases:[{modelKey:'fasth3',sceneId:'s1',video:'pilot.mp4',videoMeta:{totalSeconds:190.2,frames:294,steps:8},voiceCheck:{normalizedKoreanCER:0},review:{character:'큰 잎 하나 유지',lipSync:'입 모양 별도 검토'}}]}};renderQualityStudy();");
 assert.equal(ui.nodes.get('quality-study').hidden,false);
 const html=ui.nodes.get('quality-study-results').innerHTML;
 assert.match(html,/190.2초/);assert.match(html,/대사 오류율 0.0%/);assert.match(html,/얼굴 비교 —/);assert.match(html,/입 모양 별도 검토/);assert.match(html,/pilot.mp4/);
});
