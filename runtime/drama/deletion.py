"""Owner-selected story removal, including obsolete files and private S3 copies."""
import json,re,shutil
from contextlib import ExitStack


def purge_cloud(client,bucket,keys):
    versioned=bool(client.get_bucket_versioning(Bucket=bucket).get('Status'))
    for key in keys:
        prefix=f'artifacts/{key}/'
        paginator=client.get_paginator('list_object_versions'if versioned else'list_objects_v2')
        for page in paginator.paginate(Bucket=bucket,Prefix=prefix):
            objects=([{'Key':v['Key'],'VersionId':v['VersionId']}for kind in ('Versions','DeleteMarkers')for v in page.get(kind,[])]if versioned else[{'Key':v['Key']}for v in page.get('Contents',[])])
            if any(not obj['Key'].startswith(prefix)for obj in objects):raise RuntimeError('Unexpected object outside project prefix')
            for offset in range(0,len(objects),1000):
                result=client.delete_objects(Bucket=bucket,Delete={'Objects':objects[offset:offset+1000],'Quiet':True})
                if result.get('Errors'):raise RuntimeError('S3 resource deletion incomplete')


def delete_resources(store,projects,bucket='',client=None):
    keys=sorted(p['id']for p in projects)
    if not keys or any(not re.fullmatch(r'[0-9a-f]{32}',key)for key in keys):raise ValueError('Invalid project IDs')
    folders=[store.root/key for key in keys]
    if any(folder.is_symlink()or folder.resolve().parent!=store.root.resolve()for folder in folders):raise ValueError('Invalid project resource directory')
    with ExitStack()as locks:
        for key in keys:locks.enter_context(store.resource_lock(key))
        with store.lock:
            roots={p.get('seriesId')or p['id']for p in projects}
            current=sorted(p['id']for p in store.list()if (p.get('seriesId')or p['id'])in roots)
            if current!=keys:raise ValueError('회차 구성이 바뀌었습니다. 삭제 범위를 다시 확인해 주세요.')
            if any(store.busy(key)for key in keys):raise ValueError('생성·대기 중인 작업이 있습니다. 작업이 끝난 뒤 삭제해 주세요.')
            store.db.executemany('INSERT OR IGNORE INTO project_deletions VALUES(?)',[(key,)for key in keys]);store.db.commit()
        # Keep the durable deletion marker on failure. Retrying finishes cleanup;
        # reads, new jobs and late saves cannot recreate partially removed data.
        if bucket:
            if client is None:
                import boto3
                client=boto3.client('s3')
            purge_cloud(client,bucket,keys)
        for name in ('showcase.json','evaluation-project.json','study-published.json','quality-study-project.json'):
            pointer=store.root/name
            if pointer.is_file()and json.loads(pointer.read_text()).get('project')in keys:pointer.unlink()
        for folder in folders:
            if folder.exists():shutil.rmtree(folder)
        with store.lock:
            try:
                for table,column in [('jobs','project'),('project_locks','project'),('project_unlocks','project'),('project_lock_failures','project'),('projects','id'),('project_deletions','project')]:
                    store.db.executemany(f'DELETE FROM {table} WHERE {column}=?',[(key,)for key in keys])
                store.db.commit()
            except Exception:
                store.db.rollback();raise
    return {'ok':True,'deletedIds':keys,'deletedProjects':len(keys)}
