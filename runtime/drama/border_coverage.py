"""Authored preproduction revision: same story/dialogue, motivated visual coverage."""
from .cinematography import coverage_review

def populate_coverage(source,target):
 original={s['id']:s for s in source['scenes']};south='South outpost, predawn blue mist, cold side light from screen left, dark olive uniforms, no sunrise or studio backdrop.';north='North forest edge, the same predawn blue mist, soft cold side light from screen left, brown uniforms, no sunrise.'
 # title, length, purpose, visible IDs, source dialogue, image, action, size, camera, dramatic information
 rows=[
 ('안개 속 경계',3,'establishing',[],None,'Wide vertical view of a misty wooded boundary and an unmarked old outpost. A faint distant orange flash breaks the blue predawn. No visible people.','Hold the geography, then let a distant flash light the fog; no camera rush.','wide','locked','관객에게 새벽의 공간과 폭발 방향을 먼저 알려 준다.'),
 ('첫 보고',3,'dialogue',['minjae'],'s1','Medium shot of Minjae half turned toward a radio at the outpost, with the forest visible behind him.','He grabs the radio and reports once; brief silent reaction after the line.','medium','locked','폭발을 본 병사의 반응과 긴급성을 연결한다.'),
 ('경계 표지를 넘는 발',2,'insert',[],None,'Low detail view of two pairs of brown military boots stepping past an unmarked weathered boundary post; faces out of frame.','Two pairs of boots cross from frame right to left, one clear step each.','detail','locked','침범이라는 보고를 먼저 행동으로 보여 준다.'),
 ('지휘관의 판단',4,'dialogue',['seoyun'],'s2','Three-quarter medium shot of Seoyun at the south outpost looking toward the flash, radio near her chest.','She gives the response once, then looks toward her colleague outside the frame.','medium','pan','한서윤의 우선순위와 상황 통제를 보여 준다.'),
 ('안개 속 두 병사',4,'action',['cholsong','youngho'],'s3','Wide two-character view of Cholsong and Youngho advancing leftward through the north forest beyond the boundary post. Keep their clothing readable; faces need not fill the screen.','Follow their short leftward advance; Cholsong gives the order and Youngho listens.','wide','track','발과 인물의 공간을 연결하고 북한군 두 사람의 관계를 소개한다.'),
 ('영호의 의문',4,'dialogue',['youngho'],'s4','Over Cholsong’s blurred shoulder, Youngho stops and looks frame left toward his officer.','Youngho asks once with restrained worry; keep the other person silent.','over_shoulder','locked','같은 폭발이 북한 병사에게도 예상 밖이라는 첫 의문.'),
 ('철성의 답',4,'dialogue',['cholsong'],'s5','Reverse medium shot of Cholsong looking frame right toward Youngho, same forest axis and blue light.','He replies once and hides uncertainty; a small motivated push only at the end.','medium','push','단호한 말과 불안한 표정 사이의 균열을 드러낸다.'),
 ('관측자의 시점',3,'reveal',[],None,'Telephoto view through trees toward indistinct brown-uniformed silhouettes beyond the weathered boundary post. No identifiable face, no crosshair or tactical display.','The silhouettes move right to left behind a tree. Locked observational view.','wide','locked','대사의 침범 사실을 관객이 직접 확인한다.'),
 ('침범 보고',2.5,'dialogue',['minjae'],'s6','Side medium shot of Minjae lowering binoculars and reaching his radio at the south outpost.','Lower the binoculars, report once, eyes remain on the distance.','medium','locked','관측한 결과를 보고와 연결한다.'),
 ('늘어나는 호출',3.5,'insert',[], 's7','Detail of a plain handheld radio on an olive field table with an unmarked paper sheet and a small glowing status light. No faces.','The radio light pulses during Minjae’s off-screen report. No person appears or speaks on camera.','detail','locked','한 곳이 아니라는 규모의 확대를 소리와 소품으로 전달한다.'),
 ('서윤의 무언 반응',3,'reaction',['seoyun'],None,'Seoyun in profile, half her figure and the forest behind her visible; she listens toward frame right.','She stops moving and tightens her grip. Lips stay fully closed.','medium','locked','새로운 정보를 받은 사람의 생각할 시간을 준다.'),
 ('응답 없는 무전',3.5,'dialogue',['youngho'],'s8','Medium shot of Youngho bringing a plain handheld radio down from his ear in the north forest.','Listen briefly, look toward frame left, say the line once, then wait.','medium','locked','반대편에서도 지휘 체계가 이상함을 드러낸다.'),
 ('낯익은 목소리',4,'insert',[],'s9','Close detail of Seoyun’s plain radio in her gloved hand; her face and mouth are out of frame. South outpost blue mist in the background.','Radio playback only. Hold the object with a slight hand tremor; no visible mouth.','detail','locked','가짜 명령을 실제 발화자와 분리하여 관객이 무전임을 이해하게 한다.'),
 ('하지 않은 말',2,'reaction',['seoyun'],None,'Close view of Seoyun listening to the radio, eyes still, mouth firmly closed, same blue sidelight.','A tiny change in her eyes as she recognizes her own voice. No lip movement.','close','locked','무전의 목소리와 실제 인물이 모순됨을 시각적으로 확인한다.'),
 ('민재의 질문',2,'dialogue',['minjae'],'s10a','Over Seoyun’s blurred shoulder, medium view of Minjae looking left at her at the south outpost.','Minjae asks once; Seoyun remains silent off screen.','over_shoulder','locked','혼란을 상대의 반응에서 질문으로 바꾼다.'),
 ('서윤의 부인',2.5,'dialogue',['seoyun'],'s10b','Reverse close view of Seoyun looking right toward Minjae on the same conversation axis.','She replies quietly once, then closes her mouth and listens.','close','locked','가짜 명령이라는 반전을 명료하게 확정한다.'),
 ('북쪽에서도',3.5,'reaction',['cholsong'],'s11','Medium view of Cholsong listening to a radio held just below frame. Youngho is off screen to the right.','Youngho speaks OFF SCREEN. Cholsong’s lips stay closed; his authority gives way to shock.','medium','pull','같은 현상이 양쪽에 벌어짐을 교차 편집으로 보여 준다.'),
 ('내 명령이 아니오',3,'dialogue',['cholsong'],'s12','Close view of Cholsong in his brown cap; plain radio below his face, consistent north forest blue light.','He lowers the radio slightly, raises his eyes, says the line once, then remains silent.','close','push','두 지휘관이 같은 함정에 빠졌다는 마지막 정보.'),
 ('신호만 남은 숲',3.5,'transition',[],None,'Return to the empty misty boundary forest from the opening, a tiny outpost light in the distance, no people.','The distant light flickers once. Hold silence and the unresolved space.','wide','locked','인물의 얼굴에서 벗어나 다음 편을 기다릴 질문을 남긴다.')]
 dialogue={k:s.get('dialogue','')for k,s in original.items()};parts=dialogue['s10'].splitlines();dialogue['s10a']=parts[0];dialogue['s10b']=parts[1]
 descriptions=['인물 없는 새벽 경계 숲을 와이드로 보여 주고 먼 섬광이 안개를 밝힌다.','민재가 무전기를 잡고 폭발과 부상자 발생을 보고한다.','갈색 군화를 신은 두 인물의 발이 경계 표지를 넘어 우측에서 좌측으로 이동한다.','서윤이 폭발 방향을 보고 무전으로 구조와 인원 확인을 지시한다.','숲 속에서 철성과 영호가 같은 방향으로 전진하고 철성이 명령한다.','철성의 어깨 너머로 영호가 멈추어 서서 불안하게 질문한다.','대화 축 반대편에서 철성이 영호를 보고 답한 뒤 불안을 감춘다.','나무 사이로 경계 표지 너머 갈색 군복의 인영이 지나간다.','민재가 쌍안경을 내리고 무전으로 침범을 보고한다.','무전기 표시등이 켜지고 화면 밖 민재의 추가 침범 보고가 들린다.','서윤이 말없이 멈춰 서서 손에 쥔 무전기를 더 단단히 잡는다.','영호가 무전기를 귀에서 내리고 철성 쪽을 보며 응답이 없다고 말한다.','서윤의 손에 쥔 무전기만 보이고 서윤의 목소리로 가짜 명령이 흘러나온다.','입을 다문 서윤의 눈빛이 굳으며 자신의 목소리를 알아차린다.','서윤의 어깨 너머에서 민재가 서윤에게 명령이 맞는지 묻는다.','반대 구도에서 서윤이 자신은 아무 말도 하지 않았다고 조용히 답한다.','북쪽의 철성이 입을 다문 채 무전을 들으며 굳고 영호의 목소리가 화면 밖에서 들린다.','철성이 무전기를 조금 내리고 시선을 들며 마지막 대사를 말한다.','처음의 텅 빈 경계 숲으로 돌아가고 멀리 불빛만 한 번 깜빡인다.']
 shots=[]
 for i,(title,seconds,purpose,ids,line,image,motion,size,camera,beat)in enumerate(rows):
  northside=i in(2,4,5,6,11,16,17);location=north if northside else south
  shots.append({'id':f's{i+1}','title':title,'editDuration':seconds,'duration':5.04,'shotPurpose':purpose,'dramaticBeat':beat,'description':descriptions[i],'actorIds':ids,'dialogue':dialogue.get(line,''),'voiceover':line in('s7','s9','s11'),'visualPrompt':image+' '+location+' Fictional adults, cinematic vertical framing, no readable labels, no gore.','motionPrompt':motion,'shotSize':size,'camera':camera,'angle':'side'if i in(2,8,10)else'three_quarter','continuityNote':('북측 인물은 갈색 군복, 우→좌 진행. 'if northside else'남측 인물은 올리브색 군복. ')+'같은 새벽의 청색 조명과 안개. 무전기는 동일한 단순 휴대형 장비. '+('무전·화면 밖 음성, 보이는 입은 닫힘.'if line in('s7','s9','s11')else'시선·대화 축을 유지.'),'directionNote':beat,'seed':105000+i*179,'status':'draft','promptMode':'assisted','framingMode':'controls','aspectRatio':'9:16'})
 assert sum(s['editDuration']for s in shots)==60
 target.update(title='경계선 · 1편 촬영 기획 v2',synopsis=source['synopsis'],scenes=shots,castLocked=False,status='planned',targetDuration=60,aspectRatio='9:16',fictionNotice=source.get('fictionNotice',''),endingCard=source.get('endingCard',''),productionVoiceModel=source.get('productionVoiceModel','fish_s2'),coverageReview=coverage_review({'scenes':shots}),editorialReview={'source':'Authored shooting plan applying the surveyed short-drama-director grammar. Not an LLM inference or a generated film.','sourceProjectId':source['id'],'originalDialoguePreserved':True,'soundEffectsAndJLCuts':'proposed only; not rendered'},soundDesign={'environment':'새벽 숲의 바람과 먼 폭발의 잔향','effects':'무전 잡음·호출 표시','music':'초반 여백, 반전 이후 낮은 긴장음. 현재 기획이며 렌더링되지 않음'})
 for scene in target['scenes']:
  scene['soundDesign']=border_sound_design(scene['title']);scene['dialogueDirections']=border_performance(scene,target['actors'])
 return target


def border_sound_design(title):
 base='새벽 숲의 약한 바람과 나뭇잎 마찰음을 낮게 유지. '
 if title=='안개 속 경계':return base+'1초 부근 먼 폭발의 낮은 충격음과 짧은 잔향. 대사 없음.'
 if '발' in title:return base+'0.3초와 1.1초에 낙엽을 밟는 군화 소리. 발 동작과 맞출 것.'
 if title in ('늘어나는 호출','낯익은 목소리','응답 없는 무전'):return base+'무전 시작 전 짧은 스퀠치와 통신 잡음. 대사를 가리지 않도록 낮춤.'
 if title in ('서윤의 무언 반응','하지 않은 말','북쪽에서도'):return '짧은 정적을 강조하고 아주 낮은 숲 바람만 유지. 말소리·새 대사 추가 금지.'
 if title=='신호만 남은 숲':return base+'인물의 말소리는 없으며 끝 0.5초에 환경음을 서서히 줄임.'
 return base+'대사가 시작되면 효과음을 낮추고 대사를 우선. 발화·립싱크 트랙은 분리.'


def border_performance(scene,actors):
 from .conversation import dialogue_turns
 choices={
 '첫 보고':('urgent','폭발을 막 본 긴급 보고. 숨이 찬 빠른 말, ‘폭발’과 ‘부상자’에 강세. 문장 사이 짧게 숨을 들이쉬고 마지막 발음을 삼키지 않음.'),
 '지휘관의 판단':('firm','급박함을 누르고 지휘하는 단단한 중저음. ‘구조’와 ‘인원’에 또렷한 강세, 두 지시 사이 짧은 멈춤. 고함은 피함.'),
 '안개 속 두 병사':('firm','낮고 짧은 명령. ‘계속’에 강세를 주되 과장된 고함은 피하고 기존 북한식 말투 유지.'),
 '영호의 의문':('anxious','상관에게 묻기 망설이는 불안. 첫 호칭 뒤 짧은 멈춤, ‘폭발’에 힘을 주고 질문 끝을 약하게 올림. 북한식 어휘 유지.'),
 '철성의 답':('angry','불안을 감추는 억눌린 짜증. 첫 문장은 낮고 짧게 끊고 잠깐 멈춘 뒤 명령을 단단하게 말함. 소리 지르지 않음.'),
 '침범 보고':('urgent','관측 직후의 짧고 다급한 보고. ‘넘어왔습니다’에 강세를 주고 말끝을 명확히 닫음.'),
 '늘어나는 호출':('urgent','위협이 여러 곳임을 깨달은 긴급 무전. 첫 문장 뒤 짧은 숨, ‘한 곳이 아닙니다’를 더 무겁고 또렷하게 강조.'),
 '응답 없는 무전':('anxious','응답이 끊긴 데 대한 불안. 호칭 뒤 짧게 기다렸다가 낮은 목소리로 보고. 소대장 동지 발음과 북한식 말투 유지.'),
 '낯익은 목소리':('neutral','감정이 거의 없는 차분하고 평평한 가짜 명령. 평소 서윤의 기준 음색은 유지하고 실제 지휘관의 다급한 반응과 대비.'),
 '민재의 질문':('shocked','믿기 어려운 명령에 대한 짧은 충격. 대위님 뒤 잠깐 멈추고 의심스럽게 질문. 소리를 높이기보다 힘을 뺌.'),
 '서윤의 부인':('shocked','충격을 억누르며 낮고 느리게 부인. ‘나’ 뒤 짧은 멈춤, ‘아무 말도’에 강세. 마지막 말 뒤 입을 닫고 침묵.'),
 '북쪽에서도':('anxious','바로 옆 인물의 목소리와 무전이 같다는 불안. 작고 또렷하게 말하고 마지막을 흐리지 않음. 북한식 말투 유지.'),
 '내 명령이 아니오':('shocked','자신의 목소리가 도용됐음을 깨달은 낮은 충격. 시작 전 짧은 침묵, ‘내 명령’에 강세. 느리게 끝내고 침묵.')}
 if not scene.get('dialogue'):return []
 emotion,direction=choices.get(scene['title'],('neutral','상대에게 또렷하게 전달하되 기존 배우 음색과 말투 유지.'))
 return [{**turn,'emotion':emotion,'direction':direction}for turn in dialogue_turns({'actors':actors},scene)]
