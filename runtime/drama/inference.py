"""Lazy, mutually exclusive GPU pipelines. Every video requires a source image."""
import gc, json, os, pathlib, re, time
from .characters import is_human
from .story_contract import PLAN_SYSTEM, DIRECTION_SYSTEM, plan_schema, validate_plan_prose, direction_payload, preserve_framing, normalize_generated_dialogue
from .prompting import image_prompt, video_prompt
from .direction import CAMERAS, SHOTS, ANGLES, frame_directive, direction_schema, validate_direction

# CUDA tensor materialization in Transformers 5.20's helper thread pool can
# stall when the pipeline itself is loaded from a background serving thread.
# Keep model loading sequential; the separate HTTP event loop stays responsive.
os.environ.setdefault('HF_DEACTIVATE_ASYNC_LOAD', '1')

MODELS = json.loads(pathlib.Path(__file__).with_name('models.json').read_text())
CANDIDATES = json.loads(pathlib.Path(__file__).with_name('candidates.json').read_text())
ALL_MODELS = {**MODELS, **CANDIDATES}
SELECTION = json.loads(pathlib.Path(__file__).with_name('selection.json').read_text())
ACTIVE_MODELS = {role: ALL_MODELS[SELECTION[role]] for role in ['planner','portrait','image','video','voice']}
if SELECTION['video']=='minimax_h3':ACTIVE_MODELS['voice']=ALL_MODELS[SELECTION.get('nativeVoice','voice_clone')]

def first_json(text):
    start = text.find('{')
    if start < 0: raise ValueError('시나리오 모델이 JSON 구성을 완성하지 못했습니다.')
    return json.JSONDecoder().raw_decode(text[start:])[0]

def validate_plan_language(plan):
    return validate_plan_prose(plan)

class LocalInference:
    def __init__(self): self.kind = None; self.pipe = None; self.tokenizer = None

    @staticmethod
    def check_text_capacity(pipe, inputs, output_budget):
        config=getattr(pipe.config,'text_config',pipe.config)
        capacity=min(getattr(config,'max_position_embeddings',32768),32768)
        if inputs.input_ids.shape[-1]+output_budget>capacity:
            raise ValueError('전체 이야기 입력이 모델 토큰 한도를 초과했습니다. 원문은 자르지 않았습니다. 입력을 나누거나 줄여 주세요.')

    def clear(self):
        import torch
        self.pipe = self.tokenizer = None; self.kind = None
        gc.collect(); torch.cuda.empty_cache()

    def load(self, kind, progress):
        import torch
        if self.kind == kind: return self.pipe
        self.clear(); progress(0.02, f'{ALL_MODELS[kind]["repo"]} 모델을 준비합니다.')
        spec = ALL_MODELS[kind]
        # Safetensors memory maps can turn CPU→GPU copies into thousands of
        # tiny cold EBS reads. Sequentially fault the reviewed checkpoint into
        # the host page cache before CUDA onload (also cheap when already warm).
        from huggingface_hub.constants import HF_HUB_CACHE
        snapshot = pathlib.Path(HF_HUB_CACHE) / ('models--' + spec['repo'].replace('/', '--')) / 'snapshots' / spec['revision']
        fast = pathlib.Path(os.environ.get('SCENE_FAST_MODEL_CACHE', '/opt/dlami/nvme/scene-models')) / ('models--' + spec['repo'].replace('/', '--')) / 'snapshots' / spec['revision']
        if fast.is_dir() and (fast / '.scene-ready').exists(): snapshot = fast
        if not snapshot.is_dir(): raise FileNotFoundError('검토한 모델 버전의 가중치가 아직 준비되지 않았습니다.')
        weights = sorted(snapshot.rglob('*.safetensors'))
        buffer = bytearray(16 * 1024 * 1024)
        for index, file in enumerate(weights):
            progress(0.02, f'모델 준비 · 가중치 {index+1}/{len(weights)}')
            with file.open('rb', buffering=0) as stream:
                while stream.readinto(buffer): pass
        del buffer
        options = {'revision': spec['revision'], 'local_files_only': True, 'torch_dtype': torch.bfloat16}
        if kind in ['planner', 'planner38']:
            from transformers import AutoModelForImageTextToText, AutoTokenizer
            self.tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True)
            if kind == 'planner38':
                from transformers import BitsAndBytesConfig
                options['quantization_config'] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4', bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16)
            self.pipe = AutoModelForImageTextToText.from_pretrained(snapshot, device_map='cuda', attn_implementation='sdpa', **options).eval()
        elif kind == 'portrait':
            from diffusers import Flux2KleinPipeline
            self.pipe = Flux2KleinPipeline.from_pretrained(snapshot, **options)
            self.pipe.to('cuda')
        elif kind == 'image':
            from diffusers import QwenImageEditPlusPipeline
            self.pipe = QwenImageEditPlusPipeline.from_pretrained(snapshot, **options)
            self.pipe.enable_model_cpu_offload()
            self.pipe.vae.enable_tiling()
        elif kind == 'image21':
            from diffusers import QwenImage21Pipeline
            self.pipe = QwenImage21Pipeline.from_pretrained(snapshot, **options)
            self.pipe.enable_model_cpu_offload()
            self.pipe.vae.enable_tiling()
        elif kind == 'kandinsky6':
            from diffusers import Kandinsky6TI2VAPipeline
            self.pipe = Kandinsky6TI2VAPipeline.from_pretrained(snapshot, **options)
            # The 29B transformer does not fit a 48GB card in BF16. Group
            # offload preserves the original weights instead of quantizing it.
            self.pipe.enable_group_offload(onload_device=torch.device('cuda'), offload_device=torch.device('cpu'), offload_type='block_level', num_blocks_per_group=2, use_stream=False, exclude_modules=['vae'])
            # VAE encode/decode bypass forward(), so its root group hook does
            # not onload conv_in before tiled image encoding.
            self.pipe.vae.to('cuda')
            if hasattr(self.pipe.vae, 'enable_tiling'): self.pipe.vae.enable_tiling()
        elif kind == 'video':
            from diffusers import AutoencoderKLWan, WanImageToVideoPipeline
            vae = AutoencoderKLWan.from_pretrained(snapshot, subfolder='vae', local_files_only=True, torch_dtype=torch.float32)
            # TI2V checkpoints default to the text pipeline. Explicitly instantiate
            # I2V with expand_timesteps so the image is conditioned at every step.
            self.pipe = WanImageToVideoPipeline.from_pretrained(snapshot, vae=vae, image_encoder=None, image_processor=None, expand_timesteps=True, **options)
            self.pipe.enable_model_cpu_offload()
            self.pipe.vae.enable_tiling()
        self.kind = kind
        return self.pipe

    @staticmethod
    def callback(progress, steps):
        def cb(pipe, step, timestep, kwargs):
            progress(0.1 + 0.85 * (step + 1) / steps, f'디퓨전 {step + 1}/{steps}')
            return kwargs
        return cb

    def plan(self, scenario, genre, progress, model_kind='planner'):
        import torch
        import xgrammar as xgr
        from xgrammar.contrib.hf import LogitsProcessor
        pipe = self.load(model_kind, progress)
        instructions = PLAN_SYSTEM
        text = self.tokenizer.apply_chat_template([{'role': 'system', 'content': instructions}, {'role': 'user', 'content': f'장르: {genre}\n시나리오: {scenario}'}], tokenize=False, add_generation_prompt=True, enable_thinking=False)
        inputs = self.tokenizer(text, return_tensors='pt').to('cuda')
        self.check_text_capacity(pipe, inputs, 8192)
        schema = plan_schema()
        config = getattr(pipe.config, 'text_config', pipe.config)
        stops = pipe.generation_config.eos_token_id
        stops = stops if isinstance(stops, list) else [stops]
        info = xgr.TokenizerInfo.from_huggingface(self.tokenizer, vocab_size=config.vocab_size, stop_token_ids=stops)
        grammar = xgr.GrammarCompiler(info).compile_json_schema(json.dumps(schema), any_whitespace=False, indent=None, separators=(',', ':'))
        progress(0.12, '줄거리·배우·장면별 연출을 구성합니다.')
        from transformers import StoppingCriteria, StoppingCriteriaList
        last_update = [0.0]
        class TokenProgress(StoppingCriteria):
            def __call__(self, input_ids, scores, **kwargs):
                count = input_ids.shape[-1] - inputs.input_ids.shape[-1]
                if count % 16 == 0:
                    partial = self_tokenizer.decode(input_ids[0, inputs.input_ids.shape[-1]:], skip_special_tokens=True)
                    try:
                        if 'scenes' in first_json(partial): return True
                    except (ValueError, json.JSONDecodeError): pass
                if time.time() - last_update[0] > 2:
                    progress(min(0.9, 0.12 + count / 8192 * 0.75), f'시나리오·대사 구성 중 · {count}토큰')
                    last_update[0] = time.time()
                return False
        self_tokenizer = self.tokenizer
        with torch.inference_mode():
            output = pipe.generate(**inputs, max_new_tokens=8192, do_sample=True, temperature=0.7, top_p=0.8, top_k=20, repetition_penalty=1.0, stopping_criteria=StoppingCriteriaList([TokenProgress()]), logits_processor=[LogitsProcessor(grammar)])
        answer = self.tokenizer.decode(output[0, inputs.input_ids.shape[-1]:], skip_special_tokens=True)
        from .planner_diagnostics import record_output
        record_output(answer,model_kind)
        plan = first_json(answer)
        if not isinstance(plan.get('actors'),list) or not plan.get('scenes'): raise ValueError('등장인물과 장면 구성을 완성하지 못했습니다. 입력을 줄이거나 다시 확장해 주세요.')
        from .planner_repair import validate_or_repair
        def repair_field(field, original):
            progress(.92, '기획의 한국어 표기를 한 번 다시 확인합니다.')
            repair_system='AI 기획 결과에서 지정된 한 필드만 자연스러운 한국어로 교정합니다. 의미·사건·인물과 사용자의 고유명사 표기는 유지하세요. 다른 필드와 이야기를 다시 쓰거나 요약하지 마세요. JSON {"value":"교정한 한국어"} 하나만 출력하세요.'
            repair_input=json.dumps({'field':field,'original':original,'userScenario':scenario},ensure_ascii=False)
            text=self.tokenizer.apply_chat_template([{'role':'system','content':repair_system},{'role':'user','content':repair_input}],tokenize=False,add_generation_prompt=True,enable_thinking=False)
            tokens=self.tokenizer(text,return_tensors='pt').to('cuda')
            self.check_text_capacity(pipe,tokens,1024)
            repair_schema={'type':'object','properties':{'value':{'type':'string','minLength':1}},'required':['value'],'additionalProperties':False}
            repair_grammar=xgr.GrammarCompiler(info).compile_json_schema(json.dumps(repair_schema))
            with torch.inference_mode():
                generated=pipe.generate(**tokens,max_new_tokens=1024,do_sample=False,logits_processor=[LogitsProcessor(repair_grammar)])
            repaired_text=self.tokenizer.decode(generated[0,tokens.input_ids.shape[-1]:],skip_special_tokens=True)
            return first_json(repaired_text)['value']
        plan,repairs=validate_or_repair(plan,repair_field)
        if repairs:plan.setdefault('plannerAudit',{})['languageRepairs']=repairs
        for i, actor in enumerate(plan['actors']):
            actor.setdefault('role','lead' if i==0 else 'supporting')
            for key in ['name', 'description', 'visualPrompt']:
                if not isinstance(actor.get(key), str) or not actor[key].strip(): raise ValueError('배우 설명이 비어 있습니다.')
            actor['seed'] = 4100 + i * 183
        for i, scene in enumerate(plan['scenes']):
            scene['id'] = f's{i+1}'
            scene['dialogue'] = normalize_generated_dialogue(scene.get('dialogue',''))
            for key in ['title', 'description', 'visualPrompt', 'motionPrompt']:
                if not isinstance(scene.get(key), str) or not scene[key].strip(): raise ValueError('장면 설명이 비어 있습니다.')
            if not isinstance(scene.get('actorIds'),list) or any(x not in [a['id']for a in plan['actors']] for x in scene['actorIds']): raise ValueError('장면의 배우 참조가 잘못되었습니다.')
            scene['actorIds'] = list(dict.fromkeys(scene['actorIds']))
            scene['camera'] = scene.get('camera') if scene.get('camera') in CAMERAS else 'push'
            scene['seed'] = 42000 + i * 179; scene['generationDuration']=max(5.,float(scene.get('editDuration',5.04))); scene['duration'] = scene['generationDuration']; scene['status'] = 'draft'; scene['promptMode']='assisted'; scene['framingMode']='controls'
        return plan

    def direct(self, scene, actors, instruction, progress, model_kind='planner38', story_context=None):
        import torch, xgrammar as xgr
        from xgrammar.contrib.hf import LogitsProcessor
        pipe = self.load(model_kind, progress)
        schema=direction_schema([a['id']for a in actors])
        system=DIRECTION_SYSTEM
        user=json.dumps(direction_payload(scene,actors,instruction,story_context),ensure_ascii=False)
        text=self.tokenizer.apply_chat_template([{'role':'system','content':system},{'role':'user','content':user}],tokenize=False,add_generation_prompt=True,enable_thinking=False)
        inputs=self.tokenizer(text,return_tensors='pt').to('cuda')
        self.check_text_capacity(pipe, inputs, 4096)
        config=getattr(pipe.config,'text_config',pipe.config);stops=pipe.generation_config.eos_token_id
        info=xgr.TokenizerInfo.from_huggingface(self.tokenizer,vocab_size=config.vocab_size,stop_token_ids=stops if isinstance(stops,list)else[stops])
        grammar=xgr.GrammarCompiler(info).compile_json_schema(json.dumps(schema),any_whitespace=False,indent=None,separators=(',',':'))
        progress(.25,'장면 구도·카메라·인물 동선을 연출가 관점에서 제안합니다.')
        with torch.inference_mode():output=pipe.generate(**inputs,max_new_tokens=4096,do_sample=True,temperature=.6,top_p=.85,logits_processor=[LogitsProcessor(grammar)])
        answer=self.tokenizer.decode(output[0,inputs.input_ids.shape[-1]:],skip_special_tokens=True)
        if os.environ.get('SCENE_TASK_DIR'):(pathlib.Path(os.environ['SCENE_TASK_DIR'])/'raw-direction.txt').write_text(answer)
        try:
            result=preserve_framing(first_json(answer),scene)
            validate_direction(result,[a['id']for a in actors])
        except ValueError:
            # Quantized models can occasionally emit schema-shaped placeholders.
            # Retry once without the grammar mask; validate the same contract again.
            progress(.45,'연출 응답의 형식·한국어 검사를 통과하지 못해 한 번 다시 해석합니다.')
            retry_system=system+'\n이전 응답은 형식 또는 한국어 검사에 실패했습니다. 빈 값이나 ": " 같은 자리표시자 대신 실제 한국어 장면 설명과 연출 이유, 영어 이미지·영상 문장을 작성하세요. 마크다운 없이 완전한 JSON 객체 하나만 출력하세요.'
            retry_text=self.tokenizer.apply_chat_template([{'role':'system','content':retry_system},{'role':'user','content':user}],tokenize=False,add_generation_prompt=True,enable_thinking=False)
            retry_inputs=self.tokenizer(retry_text,return_tensors='pt').to('cuda')
            self.check_text_capacity(pipe,retry_inputs,4096)
            with torch.inference_mode():retry_output=pipe.generate(**retry_inputs,max_new_tokens=4096,do_sample=True,temperature=.4,top_p=.85)
            retry_answer=self.tokenizer.decode(retry_output[0,retry_inputs.input_ids.shape[-1]:],skip_special_tokens=True)
            if os.environ.get('SCENE_TASK_DIR'):(pathlib.Path(os.environ['SCENE_TASK_DIR'])/'raw-direction-retry.txt').write_text(retry_answer)
            result=preserve_framing(first_json(retry_answer),scene)
            validate_direction(result,[a['id']for a in actors])
            result['warnings'].append('첫 응답이 출력 검사를 통과하지 못해 한 번 다시 생성한 제안입니다.')
        result['actorIds']=list(dict.fromkeys(result['actorIds']))
        return result

    def portrait(self, actor, progress):
        import torch
        pipe = self.load('portrait', progress)
        prompt = f'Professional casting photograph of one fictional adult actor. {actor["visualPrompt"]}. Character brief (takes priority): {actor.get("description", "")}. Frontal head and shoulders portrait, looking toward camera, entire face clearly visible, natural realistic face, neutral gray studio background, soft even light, detailed skin texture, cinematic photographic realism, no text, no collage, no other people.' if is_human(actor) else f'Character reference photograph of ONE nonhuman character. {actor["visualPrompt"]}. Character brief (takes priority): {actor.get("description", "")}. Entire character clearly visible, centered on a neutral gray studio background, soft even lighting, consistent distinctive shape, color and eyes, cinematic creature visual effects, no human, no human body, no clothing, no text, no collage, no duplicate character.'
        if actor.get('visualStyle')=='animation3d':
            subject='one fictional adult animated human' if is_human(actor) else 'one nonhuman animated slime creature, no human body'
            prompt=f'High-end stylized 3D animated feature film character reference of {subject}. {actor["visualPrompt"]}. Character brief takes priority: {actor.get("description", "")}. Appealing sculpted design, expressive eyes, smooth stylized surfaces, coherent anatomy, neutral gray studio background, soft cinematic light, clear entire character, no text, no collage, no photographic skin, no live action.'
        return pipe(prompt=prompt, width=768, height=768, num_inference_steps=4, guidance_scale=1.0, generator=torch.Generator('cuda').manual_seed(actor['seed']), callback_on_step_end=self.callback(progress, 4)).images[0]

    def scene(self, scene, actors, references, seed, progress, model_kind='image'):
        import torch
        pipe = self.load(model_kind, progress)
        assembled = image_prompt(scene,actors)
        prompt = assembled['prompt']
        steps = 40 if model_kind == 'image21' else 28
        width,height=(576,1024)if scene.get('aspectRatio')=='9:16'else(1024,576)
        return pipe(image=references or None, prompt=prompt, negative_prompt=assembled['negativePrompt'], width=width, height=height, num_inference_steps=steps, true_cfg_scale=1.0 if model_kind == 'image21' else 3.5, generator=torch.Generator('cuda').manual_seed(seed), callback_on_step_end=self.callback(progress, steps)).images[0].convert('RGB')

    def video(self, scene, image, mode, progress, model_kind='video'):
        import torch
        pipe = self.load(model_kind, progress)
        quality = mode == 'quality'
        width, height, frames, steps = (1280, 704, 121, 32) if quality else (896, 512, 81, 28)
        assembled = video_prompt(scene,model_kind)
        prompt=assembled['prompt']
        kwargs = {}
        if model_kind == 'kandinsky6':
            width, height, frames, steps = 864, 480, 121, 10
            kwargs.update(sample_audio=False, expand_prompts=False)
        if scene.get('aspectRatio')=='9:16':width,height=height,width
        negative=assembled['negativePrompt']
        output = pipe(image=image, prompt=prompt, negative_prompt=negative, width=width, height=height, num_frames=frames, num_inference_steps=steps, guidance_scale=1.0 if model_kind == 'kandinsky6' else 5.0, generator=torch.Generator('cuda').manual_seed(scene['seed']), callback_on_step_end=self.callback(progress, steps), **kwargs).frames[0]
        return output, {'width': width, 'height': height, 'frames': frames, 'fps': 24, 'steps': steps, 'mode': mode, 'model': ALL_MODELS[model_kind], 'continuity': scene.get('continuity'), 'promptAudit':assembled, 'imageConditioned': True, 'inputImage': scene['image'], 'castVersion': scene.get('castVersion'), 'seed': scene['seed'], 'camera':scene['camera'],'shotSize':scene.get('shotSize'),'angle':scene.get('angle'),'motionPrompt':scene['motionPrompt']}


class Inference:
    """Run CUDA in a fresh main-thread process, never in the HTTP queue thread.

    This also bounds cancellation and prevents a failed model from poisoning
    the next model's CUDA context. Queue/job state remains in the parent.
    """
    def clear(self): pass

    def _run(self, task, payload, progress, images=None, diagnostic_context=None):
        import shutil, subprocess, tempfile
        import numpy as np
        from PIL import Image
        root = pathlib.Path(__file__).resolve().parents[2]
        tasks = pathlib.Path(os.environ.get('SCENE_DATA', root / '.runtime/drama-data')) / 'inference-tasks'
        tasks.mkdir(parents=True, exist_ok=True)
        folder = pathlib.Path(tempfile.mkdtemp(prefix=task + '-', dir=tasks))
        for i, image in enumerate(images or []): image.save(folder / f'input-{i}.png')
        request = {'task': task, 'payload': payload, 'inputCount': len(images or []), 'folder': str(folder),'diagnosticContext':diagnostic_context}
        (folder / 'request.json').write_text(json.dumps(request, ensure_ascii=False))
        env = {**os.environ, 'HF_DEACTIVATE_ASYNC_LOAD': '1', 'PYTHONUNBUFFERED': '1'}
        # Avoid reusing the parent allocator's expandable virtual memory segments.
        env.pop('PYTORCH_ALLOC_CONF', None); env.pop('PYTORCH_CUDA_ALLOC_CONF', None)
        timeout = 1800 if task == 'video' else 900
        with (folder / 'worker.log').open('w') as log:
            process = subprocess.Popen([os.sys.executable, '-m', 'runtime.drama.inference_child', str(folder / 'request.json')], cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
            started = time.time(); last = '';timed_out=False
            while process.poll() is None:
                if time.time() - started > timeout:
                    process.kill(); process.wait();timed_out=True;break
                try:
                    state = (folder / 'progress.json').read_text()
                    if state != last:
                        value = json.loads(state); progress(value['value'], value['message']); last = state
                except (FileNotFoundError, json.JSONDecodeError): pass
                time.sleep(0.5)
        archive_failed=False
        if task=='plan'and timed_out:
            from .planner_diagnostics import record_failure
            record_failure(folder,TimeoutError('plan 생성 제한 시간을 넘겼습니다.'))
        if task=='plan'and diagnostic_context:
            from .planner_diagnostics import archive_output
            try:archive_output(folder,tasks.parent,diagnostic_context)
            except Exception:
                import logging
                logging.getLogger('scene.planner').exception('Planner diagnostic archive failed; task directory retained: %s',folder.name)
                archive_failed=True
        if timed_out:raise TimeoutError(f'{task} 생성 제한 시간을 넘겼습니다. 다시 시도할 수 있습니다.')
        if process.returncode:
            error = folder / 'error.json'
            detail = json.loads(error.read_text())['error'] if error.exists() else f'모델 프로세스가 종료되었습니다 (exit {process.returncode}).'
            raise RuntimeError(detail)
        if task in ['plan','direction']: result = json.loads((folder / 'result.json').read_text())
        elif task == 'video':
            frames = np.load(folder / 'frames.npy')
            result = frames, json.loads((folder / 'result.json').read_text())
        else:
            with Image.open(folder / 'result.png') as output: result = output.convert('RGB').copy()
        if not archive_failed:shutil.rmtree(folder)
        return result

    def plan(self, scenario, genre, progress, model_kind='planner', diagnostic_context=None): return self._run('plan', {'scenario': scenario, 'genre': genre, 'model_kind': model_kind}, progress,diagnostic_context=diagnostic_context)
    def direct(self, scene, actors, instruction, progress, model_kind='planner38', story_context=None): return self._run('direction', {'scene':scene,'actors':actors,'instruction':instruction,'model_kind':model_kind,'story_context':story_context},progress)
    def portrait(self, actor, progress): return self._run('portrait', {'actor': actor}, progress)
    def scene(self, scene, actors, references, seed, progress, model_kind='image'):
        return self._run('scene', {'scene': scene, 'actors': actors, 'seed': seed, 'model_kind': model_kind}, progress, references)
    def video(self, scene, image, mode, progress, model_kind='video'):
        return self._run('video', {'scene': scene, 'mode': mode, 'model_kind': model_kind}, progress, [image])
