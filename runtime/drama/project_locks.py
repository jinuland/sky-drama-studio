"""Owner-scoped locks; whole-vault unlock stays active until explicitly locked."""
import hashlib,hmac,secrets,time
from .accounts import password_hash

class ProjectLocks:
 def __init__(self,store):
  self.store=store
  with store.lock:
   store.db.execute('CREATE TABLE IF NOT EXISTS project_locks (project TEXT PRIMARY KEY,salt TEXT,digest TEXT)')
   store.db.execute('CREATE TABLE IF NOT EXISTS project_unlocks (project TEXT,session TEXT,expires REAL,PRIMARY KEY(project,session))')
   store.db.execute('CREATE TABLE IF NOT EXISTS vault_states (account TEXT PRIMARY KEY,unlocked INTEGER NOT NULL)')
   store.db.execute('CREATE TABLE IF NOT EXISTS project_lock_failures (project TEXT,session TEXT,created REAL)');store.db.commit()
 def root(self,p):return p.get('seriesId')or p['id']
 def row(self,p):
  with self.store.lock:return self.store.db.execute('SELECT salt,digest FROM project_locks WHERE project=?',(self.root(p),)).fetchone()
 def hidden(self,p):return self.row(p)is not None
 def allowed(self,p,session):
  if not self.hidden(p):return True
  if not session:return False
  with self.store.lock:
   db=self.store.db;key=self.session_key(session);now=time.time()
   account=db.execute('SELECT s.account FROM account_sessions s JOIN vault_states v ON v.account=s.account WHERE s.token_hash=? AND s.expires>? AND v.unlocked=1',(key,now)).fetchone()
   if account:
    owner=db.execute('SELECT owner FROM projects WHERE id=?',(p['id'],)).fetchone()
    if owner and owner[0]==self.store.owner('account:'+account[0]):return True
   return bool(db.execute('SELECT 1 FROM project_unlocks WHERE project=? AND session=? AND expires>?',(self.root(p),key,now)).fetchone())
 @staticmethod
 def session_key(session):return hashlib.sha256(session.encode()).hexdigest()
 def hide_pending(self,p):
  with self.store.lock:
   self.store.db.execute('INSERT OR IGNORE INTO project_locks VALUES(?,NULL,NULL)',(self.root(p),));self.store.db.commit()
 def authorize_setup(self,p,account_id,password,session):
  now=time.time();key='setup:'+account_id;root=self.root(p)
  with self.store.lock:
   db=self.store.db;db.execute('DELETE FROM project_lock_failures WHERE created<?',(now-300,))
   if db.execute('SELECT count(*) FROM project_lock_failures WHERE project=? AND session=?',(root,key)).fetchone()[0]>=8:raise RuntimeError('잠시 후 다시 시도해 주세요.')
   row=db.execute('SELECT salt,password_hash FROM accounts WHERE id=?',(account_id,)).fetchone()
   ok=bool(row and hmac.compare_digest(password_hash(password,row[0]),row[1]))
   if not ok:db.execute('INSERT INTO project_lock_failures VALUES(?,?,?)',(root,key,now))
   else:db.execute('DELETE FROM project_lock_failures WHERE project=? AND session=?',(root,key))
   db.commit();return ok
 def configure(self,p,password):
  if len(password)<8:raise ValueError('프로젝트 비밀번호는 8자 이상 입력해 주세요.')
  salt=secrets.token_hex(16);digest=password_hash(password,salt)
  with self.store.lock:
   self.store.db.execute('INSERT OR REPLACE INTO project_locks VALUES(?,?,?)',(self.root(p),salt,digest))
   self.store.db.execute('DELETE FROM project_unlocks WHERE project=?',(self.root(p),));self.store.db.commit()
 def unlock(self,p,password,session):
  now=time.time();grant_key=self.session_key(session);root=self.root(p)
  with self.store.lock:
   db=self.store.db
   account=db.execute('SELECT account FROM account_sessions WHERE token_hash=?',(grant_key,)).fetchone()
   key='unlock:'+(account[0]if account else grant_key)
   db.execute('DELETE FROM project_lock_failures WHERE created<?',(now-300,))
   if db.execute('SELECT count(*) FROM project_lock_failures WHERE project=? AND session=?',(root,key)).fetchone()[0]>=8:raise RuntimeError('잠시 후 다시 시도해 주세요.')
   row=self.row(p)
   if not row or not row[0]or not hmac.compare_digest(password_hash(password,row[0]),row[1]):
    db.execute('INSERT INTO project_lock_failures VALUES(?,?,?)',(root,key,now));db.commit();return False
   db.execute('DELETE FROM project_lock_failures WHERE project=? AND session=?',(root,key))
   db.execute('INSERT OR REPLACE INTO project_unlocks VALUES(?,?,?)',(root,grant_key,now+900));db.commit();return True
 def lock(self,p,session):
  with self.store.lock:
   self.store.db.execute('DELETE FROM project_unlocks WHERE project=? AND session=?',(self.root(p),self.session_key(session)));self.store.db.commit()
 def show_all(self,projects,account_id,password,session):
  if not self.authorize_setup({'id':'vault'},account_id,password,session):return False
  with self.store.lock:
   self.store.db.execute('INSERT OR REPLACE INTO vault_states VALUES(?,1)',(account_id,));self.store.db.commit()
  return True
 def hide_all(self,session):
  with self.store.lock:
   db=self.store.db;key=self.session_key(session)
   account=db.execute('SELECT account FROM account_sessions WHERE token_hash=?',(key,)).fetchone()
   if account:
    db.execute('INSERT OR REPLACE INTO vault_states VALUES(?,0)',(account[0],))
    roots={self.root(p)for p in self.store.list('account:'+account[0])}
    db.executemany('DELETE FROM project_unlocks WHERE project=?',[(root,)for root in roots])
   db.execute('DELETE FROM project_unlocks WHERE session=?',(key,));db.commit()
 def unhide(self,p):
  with self.store.lock:
   self.store.db.execute('DELETE FROM project_locks WHERE project=?',(self.root(p),));self.store.db.execute('DELETE FROM project_unlocks WHERE project=?',(self.root(p),));self.store.db.commit()
