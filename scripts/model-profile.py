#!/usr/bin/env python3
"""Select a documented recipe before downloading; never silently substitute models."""
import argparse,json,pathlib
p=argparse.ArgumentParser();p.add_argument('profile',choices=['baseline','original']);a=p.parse_args()
root=pathlib.Path(__file__).resolve().parents[1];file=root/'runtime/drama/selection.json';value=json.loads(file.read_text())
value.update({'planner':'planner38','portrait':'portrait','image':'image','video':'video','voice':'voice_clone','nativeVoice':'voice_clone'}if a.profile=='baseline'else{'planner':'planner38','portrait':'portrait','image':'image21','video':'minimax_h3','voice':'fish_s2','nativeVoice':'voice_clone'})
value['status']='packaged_recipe';value['note']='Installation recipe only; verify actual generated media on this deployment.'
file.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n');print('Selected '+a.profile+'; restart API after installing required models.')
