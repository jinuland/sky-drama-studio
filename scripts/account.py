#!/usr/bin/env python3
"""Create/reset an account without accepting or printing a plaintext password argument."""
import argparse, getpass, os
from runtime.drama.accounts import Accounts
from runtime.drama.store import Store
p=argparse.ArgumentParser();p.add_argument('username');a=p.parse_args()
pw=getpass.getpass('Password (at least 12 characters): ')
if len(pw)<12 or pw!=getpass.getpass('Repeat password: '):p.error('Password too short or mismatch')
s=Store(os.environ.get('SCENE_DATA','.runtime/drama-data'))
try:Accounts(s).provision(a.username,pw)
finally:s.db.close()
print('Account created/reset; existing sessions revoked.')
