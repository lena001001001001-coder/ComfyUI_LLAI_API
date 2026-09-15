from .nodes_grok_imagine_video import RelayGrokImagineVideo

class LLQuerenGrok(RelayGrokImagineVideo):
    @classmethod
    def INPUT_TYPES(cls):
        d = super().INPUT_TYPES()
        d['required']['model'] = (['grok-imagine-video','grok-imagine-video-1.5-preview'], {'default':'grok-imagine-video'})
        d['required']['resolution'] = (['480p','720p','1080p'], {'default':'720p'})
        d['required']['api_key'] = ('STRING', {'default':'', 'multiline':False})
        for i in range(4, 8):
            d['optional'][f'image{i}'] = ('IMAGE', {'forceInput': True})
        d['optional'].pop('api_base', None)
        d['optional']['api_base'] = (['https://cn.llai.xin/'], {'default': 'https://cn.llai.xin/'})
        return d
    def generate_grok_imagine_video(self, *args, **kwargs):
        kwargs['api_base'] = 'https://cn.llai.xin/'
        return super().generate_grok_imagine_video(*args, **kwargs)

NODE_CLASS_MAPPINGS={'LLQuerenGrok':LLQuerenGrok}
NODE_DISPLAY_NAME_MAPPINGS={'LLQuerenGrok':'LL-q-grok-video'}
