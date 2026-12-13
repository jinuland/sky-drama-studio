"""Compile shot-local continuity into both still and motion requests.

World/cast notes are deliberately not copied: an off-screen prop owner must
not become a newly visible actor just because the story tracks that prop.
"""
def continuity_prompt(scene,phase):
    start=str(scene.get('imageContinuity') or '').strip()
    motion=str(scene.get('motionContinuity') or '').strip()
    if not start and (phase=='image' or not motion):return ''
    parts=['SHOT-LOCAL CONTINUITY: Apply only within the specified crop. Off-screen people or props stay off-screen; this does not request additional visible faces or bodies.']
    if start:parts.append('IMAGE START STATE: '+start)
    if phase=='video' and motion:parts.append('ALLOWED ACTION AND END STATE: '+motion)
    return '\n'.join(parts)
