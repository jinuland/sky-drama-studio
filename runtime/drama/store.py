"""Durable single-GPU queue and project storage; no model imports."""
import hashlib, json, pathlib, sqlite3, threading, time, uuid

ACTOR_JOBS = frozenset(['character','voice_candidate'])
SCENE_JOBS = frozenset(['image','image_candidates','video','dub','upscale','direction','image_repair','continuity_check'])

def jobs_conflict(kind, target, other_kind, other_target):
    if not target or not other_target:return True
    if kind in ACTOR_JOBS and other_kind in ACTOR_JOBS:return str(target)==str(other_target)
    if (kind in ACTOR_JOBS and other_kind in SCENE_JOBS)or(kind in SCENE_JOBS and other_kind in ACTOR_JOBS):return False
    return not(kind in SCENE_JOBS and other_kind in SCENE_JOBS and str(target)!=str(other_target))

class Store:
    def __init__(self, root):
        self.root = pathlib.Path(root); self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.resource_locks = {}
        self.db = sqlite3.connect(self.root / 'studio.sqlite3', check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, owner TEXT, data TEXT, created REAL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, project TEXT, kind TEXT, target TEXT, state TEXT, data TEXT, created REAL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS account_sessions (token_hash TEXT PRIMARY KEY, account TEXT NOT NULL, expires REAL NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS login_failures (username TEXT NOT NULL, created REAL NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS project_deletions (project TEXT PRIMARY KEY)')
        self.db.commit()

    @staticmethod
    def owner(token): return hashlib.sha256(token.encode()).hexdigest()

    def create(self, token, scenario, genre):
        key = uuid.uuid4().hex
        project = {'id': key, 'title': '새로운 이야기', 'scenario': scenario, 'genre': genre, 'status': 'draft', 'actors': [], 'scenes': [], 'castLocked': False, 'castVersion': 1, 'createdAt': time.time()}
        with self.lock:
            self.db.execute('INSERT INTO projects VALUES (?,?,?,?)', (key, self.owner(token), json.dumps(project, ensure_ascii=False), time.time())); self.db.commit()
        (self.root / key).mkdir(exist_ok=True)
        return project

    def resource_lock(self, key):
        with self.lock:return self.resource_locks.setdefault(key, threading.RLock())

    def get(self, key, token=None, include_deleting=False):
        with self.lock:
            row = self.db.execute('SELECT owner,data FROM projects WHERE id=?', (key,)).fetchone()
            if not include_deleting and self.db.execute('SELECT 1 FROM project_deletions WHERE project=?',(key,)).fetchone():raise KeyError(key)
        if not row or (token is not None and row[0] != self.owner(token)): raise KeyError(key)
        return json.loads(row[1])

    def put(self, project):
        with self.lock:
            if self.db.execute('SELECT 1 FROM project_deletions WHERE project=?',(project['id'],)).fetchone():raise KeyError(project['id'])
            # A GPU worker may save an older snapshot after a user renames a project.
            row = self.db.execute('SELECT data FROM projects WHERE id=?', (project['id'],)).fetchone()
            saved = json.loads(row[0]) if row else {}
            if saved.get('metadataOverrides'):
                project['metadataOverrides'] = saved['metadataOverrides']
                project.update(saved['metadataOverrides'])
                project['updatedAt'] = saved['updatedAt']
            self.db.execute('UPDATE projects SET data=? WHERE id=?', (json.dumps(project, ensure_ascii=False), project['id'])); self.db.commit()

    def edit_metadata(self, key, changes):
        with self.lock:
            project = self.get(key)
            overrides = {**project.get('metadataOverrides', {}), **changes}
            project.update(changes, metadataOverrides=overrides, updatedAt=time.time())
            # Write atomically; put() intentionally preserves the last saved overrides.
            self.db.execute('UPDATE projects SET data=? WHERE id=?', (json.dumps(project, ensure_ascii=False), key))
            self.db.commit()
            return project

    def update(self, key, change):
        with self.lock:
            project = self.get(key); change(project); self.put(project)
            return project

    def list(self, token=None):
        with self.lock:
            if token is None:
                rows = self.db.execute('SELECT data FROM projects ORDER BY created DESC').fetchall()
            else:
                rows = self.db.execute('SELECT data FROM projects WHERE owner=? ORDER BY created DESC', (self.owner(token),)).fetchall()
        return sorted((json.loads(r[0]) for r in rows), key=lambda p: p.get('updatedAt', p['createdAt']), reverse=True)

    def jobs(self, key):
        with self.lock:
            rows = self.db.execute('SELECT id,kind,target,state,data,created FROM jobs WHERE project=? ORDER BY created', (key,)).fetchall()
        return [{'id': r[0], 'kind': r[1], 'target': r[2], 'state': r[3], **json.loads(r[4]), 'createdAt': r[5]} for r in rows]

    def enqueue(self, key, kind, target='', options=None):
        with self.lock:
            self.get(key)
            if self.db.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0] >= 12: raise ValueError('현재 생성 대기열이 가득 찼습니다. 잠시 후 다시 시도해 주세요.')
            active = self.db.execute("SELECT kind,target FROM jobs WHERE project=? AND state IN ('queued','running')", (key,)).fetchall()
            if any(jobs_conflict(kind,target,k,t) for k,t in active):
                raise ValueError('같은 장면 또는 프로젝트 전체에 영향을 주는 작업이 진행 중입니다. 다른 장면은 각각 대기열에 추가할 수 있습니다.')
            job = uuid.uuid4().hex
            self.db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?)', (job, key, kind, str(target), 'queued', json.dumps({'message': 'Bedrock 기획 요청을 기다리고 있습니다.'if kind=='plan'and(options or {}).get('plannerModel','').startswith('bedrock_')else'GPU 순서를 기다리고 있습니다.', 'progress': 0, 'options': options or {}}), time.time())); self.db.commit()
        return job

    def next(self,cloud_only=None):
        with self.lock:
            where="state='queued'"
            cloud="(kind='world_proposal' OR (kind='plan' AND COALESCE(json_extract(data,'$.options.plannerModel'),'') LIKE 'bedrock_%'))"
            if cloud_only is not None:where+=' AND '+(''if cloud_only else'NOT ')+cloud
            row=self.db.execute('SELECT id,project,kind,target,data FROM jobs WHERE '+where+' ORDER BY created LIMIT 1').fetchone()
            if not row: return None
            self.db.execute("UPDATE jobs SET state='running' WHERE id=?", (row[0],)); self.db.commit()
        return {'id': row[0], 'project': row[1], 'kind': row[2], 'target': row[3], **json.loads(row[4])}

    def job_update(self, key, state=None, **values):
        with self.lock:
            row = self.db.execute('SELECT data,state FROM jobs WHERE id=?', (key,)).fetchone()
            data = {**json.loads(row[0]), **values}
            self.db.execute('UPDATE jobs SET state=?,data=? WHERE id=?', (state or row[1], json.dumps(data, ensure_ascii=False), key)); self.db.commit()

    def recover(self):
        with self.lock:
            rows = self.db.execute("SELECT id FROM jobs WHERE state='running'").fetchall()
            for row in rows: self.job_update(row[0], 'failed', message='서버 재시작으로 작업이 중단되었습니다. 다시 생성할 수 있습니다.', error='interrupted')

    def busy(self, key): return any(j['state'] in ('queued', 'running') for j in self.jobs(key))

def invalidate_scene(scene):
    # Keep prior versions as files, but never export a stale video after an edit.
    for field in ['image', 'video', 'imageCheck', 'videoCheck', 'approved', 'imageMeta', 'videoMeta', 'continuity']:
        scene.pop(field, None)
    scene['status'] = 'draft'
    invalidate_dub(scene)

def invalidate_dub(scene):
    # Native A/V already contains the old words and voice in its video file.
    if scene.get('videoMeta',{}).get('nativeAudio'):
        for field in ['video','videoMeta','videoCheck']:scene.pop(field,None)
        scene['status']='image_ready'if scene.get('image')else'draft'
    for field in ['voiceAudio', 'voiceMeta', 'voiceCheck', 'dubbedVideo', 'dubMeta', 'dubCheck', 'dubVoiceAudio','dubVoiceCheck','upscaledVideo', 'upscaleMeta', 'upscaleCheck']:
        scene.pop(field, None)

def invalidate_voice(project, actor_id):
    project.pop('export', None)
    project.get('benchmarks', {}).pop('voice', None)
    for scene in project['scenes']:
        if actor_id in scene['actorIds'] or scene.get('voiceMeta',{}).get('actorId')==actor_id: invalidate_dub(scene)

def invalidate_cast(project):
    project['castVersion'] += 1; project['castLocked'] = False
    project.pop('export', None)
    project.pop('benchmarks', None)
    for scene in project['scenes']: invalidate_scene(scene)
