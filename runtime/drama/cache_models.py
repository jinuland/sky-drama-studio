import argparse, concurrent.futures, json, pathlib
from huggingface_hub import snapshot_download

p = argparse.ArgumentParser(); p.add_argument('--candidates', action='store_true'); p.add_argument('--selected',action='store_true'); p.add_argument('--ready-marker',action='store_true'); p.add_argument('--roles', default=''); p.add_argument('--cache-dir'); args = p.parse_args()
models = json.loads(pathlib.Path(__file__).with_name('candidates.json' if args.candidates else 'models.json').read_text())
if args.selected:
    models.update(json.loads(pathlib.Path(__file__).with_name('candidates.json').read_text()))
    selection=json.loads(pathlib.Path(__file__).with_name('selection.json').read_text())
    roles=args.roles.split(',') if args.roles else ['planner','portrait','image','video','voice']
    models={selection[role]:models[selection[role]] for role in roles}
elif args.roles: models = {k: v for k, v in models.items() if k in args.roles.split(',')}
def cache(item):
    key, value = item
    print('Downloading', key, value['repo'], flush=True)
    ignored = ['*.pt', '*.pth', '*.onnx', '*.msgpack', '*.h5', '*.gguf', '*.md', '*.png', '*.jpg']
    if not value.get('allowBin'): ignored.append('*.bin')
    if value.get('allowPth'): ignored.remove('*.pth')
    snapshot=pathlib.Path(snapshot_download(value['repo'], revision=value['revision'], ignore_patterns=ignored, allow_patterns=value.get('allowPatterns'), cache_dir=args.cache_dir, max_workers=4))
    if args.ready_marker:
        files=[file for file in snapshot.rglob('*') if file.is_file() or file.is_symlink()]
        if not files or any(not file.is_file() for file in files):raise RuntimeError('Incomplete model snapshot: '+key)
        marker=snapshot/'.scene-ready'
        if not marker.exists():marker.write_text(value['revision']+'\n')
    print('READY', key, flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    list(pool.map(cache, models.items()))
