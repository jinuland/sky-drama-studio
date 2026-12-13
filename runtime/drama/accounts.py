"""Password accounts and revocable server-side sessions, stored in SQLite."""
import hashlib, hmac, secrets, time, uuid

SESSION_SECONDS=7*86400

def password_hash(password,salt):
    return hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),600000).hex()

class Accounts:
    def __init__(self,store): self.store=store
    def provision(self,username,password):
        salt=secrets.token_hex(16)
        return self.provision_hash(username,salt,password_hash(password,salt))
    def provision_hash(self,username,salt,digest):
        with self.store.lock:
            db=self.store.db
            row=db.execute('SELECT id FROM accounts WHERE username=?',(username,)).fetchone()
            uid=row[0]if row else uuid.uuid4().hex
            db.execute('INSERT INTO accounts(id,username,salt,password_hash) VALUES(?,?,?,?) ON CONFLICT(username) DO UPDATE SET salt=excluded.salt,password_hash=excluded.password_hash',(uid,username,salt,digest))
            db.execute('DELETE FROM account_sessions WHERE account=?',(uid,));db.commit()
            return uid
    def migrate_all(self,uid):
        with self.store.lock:
            count=self.store.db.execute('UPDATE projects SET owner=?',(self.store.owner('account:'+uid),)).rowcount
            self.store.db.commit();return count
    def login(self,username,password):
        now=time.time()
        with self.store.lock:
            db=self.store.db
            db.execute('DELETE FROM login_failures WHERE created<?',(now-300,))
            failures=db.execute('SELECT count(*) FROM login_failures WHERE username=?',(username,)).fetchone()[0]
            if failures>=8:db.commit();raise RuntimeError('잠시 후 다시 로그인해 주세요.')
            row=db.execute('SELECT id,salt,password_hash FROM accounts WHERE username=?',(username,)).fetchone()
            salt=row[1]if row else '0'*32
            actual=password_hash(password,salt)
            if not row or not hmac.compare_digest(actual,row[2]):
                db.execute('INSERT INTO login_failures VALUES(?,?)',(username,now));db.commit();return None
            db.execute('DELETE FROM login_failures WHERE username=?',(username,))
            token=secrets.token_hex(32)
            db.execute('DELETE FROM account_sessions WHERE expires<?',(now,))
            db.execute('INSERT INTO account_sessions VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),row[0],now+SESSION_SECONDS));db.commit()
            return token
    def identity(self,token):
        if not token or len(token)!=64:return None
        with self.store.lock:
            row=self.store.db.execute('SELECT a.id,a.username FROM account_sessions s JOIN accounts a ON a.id=s.account WHERE s.token_hash=? AND s.expires>?',(hashlib.sha256(token.encode()).hexdigest(),time.time())).fetchone()
        return {'id':row[0],'username':row[1]}if row else None
    def logout(self,token):
        with self.store.lock:
            self.store.db.execute('DELETE FROM account_sessions WHERE token_hash=?',(hashlib.sha256((token or '').encode()).hexdigest(),));self.store.db.commit()
