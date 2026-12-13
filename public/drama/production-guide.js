(async()=>{
 const el=document.getElementById('production-guide-results'),status=document.getElementById('production-guide-status');
 const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 try{
  const response=await fetch('/api/quality-study');if(!response.ok)throw new Error(response.status===423?'잠긴 비교 프로젝트입니다. 보관함에서 먼저 열어 주세요.':'현재 계정의 실측 비교 자료를 불러오지 못했습니다.');
  const p=await response.json(),cases=p.qualityStudy?.cases||[];
  status.textContent=`${p.title} · ${cases.filter(c=>c.status==='generated').length}건 생성 · 개별 장면 원본과 실행 시간을 확인하세요.`;
  el.innerHTML='<div class="table-wrap"><table><thead><tr><th>기능 / 모델</th><th>이 사례의 결과</th><th>생성 시간</th><th>원본</th></tr></thead><tbody>'+cases.map(c=>{
   const task=c.kind==='image'?'배우 참조 이미지':c.kind==='voice'?'두 배우 음성 복제':c.sceneId==='s1'?'1인 고개 돌리기':'두 인물 장면';
   const seq=c.faceCheck?.sequence,face=seq?`얼굴 검사 ${seq.scannedFrames-seq.reviewFrames.length}/${seq.scannedFrames}프레임`:c.faceCheck?`얼굴 ${c.faceCheck.status==='matched'?'비교 기준 통과':'직접 검토'}`:'';
   const technical=c.error&&/ffmpeg|No space left|TimeoutExpired/.test(c.error);
   const result=c.status==='generated'?`생성됨 · ${face||'음성 결과 검토 필요'}`:c.status==='running'?'실행 중':technical?'실행 오류 · 모델 품질 판정 보류':'실행 실패 · 원본 로그 보관';
   const file=c.video||c.image||c.audio;const url=file?`/api/projects/${encodeURIComponent(p.id)}/media/${encodeURIComponent(file)}`:'';
   return `<tr><td>${escape(task)}<br><strong>${escape(c.repo||c.modelKey)}</strong></td><td>${escape(result)}</td><td>${typeof c.seconds==='number'?escape(c.seconds.toFixed(1))+'초':'측정 전'}${c.reusedOriginal?' · 기존 실측':''}</td><td>${url?`<a href="${url}" target="_blank" rel="noopener">생성 원본 보기 ↗</a>`:'—'}</td></tr>`;
  }).join('')+'</tbody></table></div>';
 }catch(e){status.textContent=e.message;}
})();
