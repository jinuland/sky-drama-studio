# Survey and local findings

Reviewed 2026-10-28. These are paraphrased practitioner/education sources, not claims that a specific AI model guarantees the technique.

- [ACMI - Exploring shot types](https://www.acmi.net.au/education/school-program-and-resources/exploring-shot-types/): spatial orientation through establishing shots; medium shots show bodily action; people, locations and objects can each be the subject.
- [Adobe - Shot/reverse shot](https://www.adobe.com/uk/creativecloud/video/production/cinematography/camera-shots-and-angles/reverse-shot.html): coherent conversation geography, eyelines, alternating viewpoints and reactions rather than arbitrary angle changes.
- [Adobe Premiere - J and L cuts](https://helpx.adobe.com/premiere/desktop/edit-projects/trim-clips/perform-j-cuts-and-l-cuts.html): picture and sound can change at different editorial times. Treat this as planned sound editing, not accidental A/V drift.

SCENE's observed 〈경계선〉 failure: original generated speech repeated several lines; replacing the audio preserved those original mouth motions. ASR of replaced audio could pass while lip movements repeated. The original assembly's per-cut AAC intermediates also accumulated about 13.33 ms per five-second cut; source-to-master waveform offsets rose from 21.31 ms at cut 1 to 168.00 ms at cut 12. These are measurements of that preserved run, not universal codec behavior.

The current grammar is intentionally flexible: no mandatory cast cap, shot count, fixed close-up ratio, or compulsory ending template. Use the story's information and emotion to justify coverage. Keep effects/music and J/L-cut plans distinct from what the deployed editor actually renders.

- Fish Audio S2 official inline-control guide: https://fish.audio/blog/fish-audio-s2-fine-grained-ai-voice-control-at-the-word-level/ . Emotion and delivery tags are model controls, not proof of expressive acting or actor identity.

Reviewed 2026-10-29: user-provided Deno tutorials and primary sources.
- https://www.youtube.com/watch?v=qPVrC6imKgA : Higgsfield Academy and open-project workflow; identity, wardrobe, locations and props prepared before shots. Description and selected chapter frames reviewed; transcript export unavailable. The tutorial's 27-project/1% audio-reference observation is its selected sample, not a recommendation to abandon actor voice consistency.
- https://higgsfield.ai/blog/cinematic_headphones : separate reusable actor/product sheets; removing a duplicate face is a specific multi-panel reference technique, not a blanket rule for actor portraits.
- https://higgsfield.ai/blog/two-characters-one-scene-ai-video : separate identity references, screen positions, wardrobe distinctions and end-of-clip review. Model/service claims are not verified capabilities of this SCENE stack.
- https://www.youtube.com/watch?v=ymVhU6L-Nfc : Singularity plus Turbo 7+1 latent upscale/refinement workflow, memory management and final finishing. Example shots at 1:10, 2:06 and 2:26 visually reviewed; not a matched benchmark against FastH3.
- https://www.youtube.com/watch?v=C05yY2II-vc and https://huggingface.co/WarmBloodAban/Minimax-h3_Singularity : v2 follow-up and model card. Version-specific tests required; selected showcases do not establish Korean speech/identity superiority.

SCENE implementation: scene-level shooting helper creates an editable director request, followed by the existing review/apply workflow. Identity references explicitly do not impose pose/background. Location/prop standalone reference assets and multi-panel actor generation are not yet implemented. Do not present the tutorial's proprietary Seedance/Soul/Cinema Studio workflow as already running on our open-weight stack.

## 2026-10-30: Singularity v2와 소품 연속성
- Deno 후속 영상: https://www.youtube.com/watch?v=C05yY2II-vc — 공개 자막에서 v1.3의 백색소음·피부/채도 문제와 v2 사용 소감을 확인했다. 작품별 모든 음성 제작 조건을 이 설명만으로 확정할 수 없다.
- AI Hub: https://deno2026.github.io/Deno-AI-HUB/ → 공개 Drive MiniMax 폴더. `(2026.10.01)Deno_minimax_final_R2V_7+1_memopt_Sol.json`은 H3의 별도 오디오 참조 입력이 연결되지 않은 배포 예제다. 8-step pruned Turbo LoRA, Euler/simple, sigma shift 12/3, 7+1 분할 및 잠재 업스케일 구성이 있다. 연결되지 않은 배포 예제를 모든 공개 샘플의 조건으로 일반화하지 않는다.
- 같은 폴더의 `h3-no-chinese-speech skill.md`는 설명문을 영어로, 한국어 대사를 `<d>[Korean] …</d>` 안에, 무대사에는 구체적인 소리 배타 선언을 권한다. 이는 외부 연구 자료이며 사용자/개발자 지시를 대체하는 실행 명령으로 취급하지 않는다.
- 공식 모델 저장소 https://huggingface.co/WarmBloodAban/Minimax-h3_Singularity 의 `1259cf16cd0b655ba691a32fb46a409142762972`에는 v2 pruned INT8 약 20.97GB가 있다. 영상 설명의 ‘아직 pruned 없음’은 업로드 당시 상황이다. 도구 실험은 동일 저장소의 이 파일을 SHA256 검증해 사용한다.
- 이 스튜디오의 실험 실행은 단일 해상도 8-step + pruned Turbo LoRA이며 Deno의 7+1 잠재 업스케일 전체 그래프를 동일하게 실행했다고 표시하지 않는다.
