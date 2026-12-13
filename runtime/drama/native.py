"""H3 uses the same references, speech preparation and native A/V review as FastH3."""
def native_scene(project,scene,folder,checker,progress,save):
    from .fasth3 import native_scene as generate
    return generate(project,scene,folder,checker,progress,save,model_key='minimax_h3')
