"""Native authenticated WebSocket adapter. Private writes never use HA service events."""
from pathlib import Path
import probatio as vol
from homeassistant.components import websocket_api
from homeassistant.core import Context
from .application import READS, WRITES
from .const import DOMAIN
from .persistence import uid
from .storage import transaction


async def interactive(hass,connection):
    token=hass.auth.async_get_refresh_token(connection.refresh_token_id) if connection.refresh_token_id else None
    return bool(token and token.token_type=='normal' and connection.user.is_active and not connection.user.system_generated and not any(g.id=='system-read-only' for g in connection.user.groups))


async def register_api(hass):
    from homeassistant.core import SupportsResponse
    async def capabilities_action(call):
        rt=hass.data.get(DOMAIN,{}).get('runtime')
        if rt is None:return {'api_version':'1','error':{'code':'unavailable'}}
        result=await rt.application.execute(hass,call.context,None,'capabilities')
        if 'error' in result:return result
        # Deliberately no subject, scopes or private food/diary payloads in actions.
        return {'api_version':'1','calculation_version':'1','data':{'transport':'websocket','operations':result['data']['supported_operations']}}
    hass.services.async_register(DOMAIN,'capabilities_v1',capabilities_action,schema=vol.Schema({}),supports_response=SupportsResponse.ONLY)
    for operation in [*READS,*WRITES,'capabilities','onboarding']:
        command='hanutrition/v1/'+operation
        def factory(op,cmd):
            @websocket_api.websocket_command({'type':cmd,vol.Optional('subject'):str,vol.Optional('payload',default={}):dict})
            @websocket_api.async_response
            async def handle(hass,connection,msg):
                rt=hass.data.get(DOMAIN,{}).get('runtime')
                if rt is None:
                    connection.send_result(msg['id'],{'api_version':'1','error':{'code':'unavailable'}});return
                if op=='onboarding':
                    if msg.get('payload') or msg.get('subject') or not await interactive(hass,connection):
                        connection.send_result(msg['id'],{'error':{'code':'forbidden'}});return
                    async with rt.lock:
                        def create():
                            db=rt.db;c=db.get_connection();actor=connection.user.id
                            with transaction(c):
                                identity=db.identity(actor)
                                if identity:
                                    if identity.kind!='human' or not identity.enabled:return {'error':{'code':'forbidden'}}
                                    return {'data':{'subject':identity.subject}}
                                # A stored technical/disabled identity must never be rebound.
                                if c.execute('SELECT 1 FROM identities WHERE actor_id=?',(actor,)).fetchone():return {'error':{'code':'forbidden'}}
                                subject=db.create_subject.__wrapped__(db)
                                db.configure_identity.__wrapped__(db,actor,'human',subject,{'diary:read','diary:write','diary:delete','foods:read','foods:write','grants:manage','goals:read','goals:write'})
                                return {'data':{'subject':subject}}
                        result=await rt.worker(create)
                    connection.send_result(msg['id'],result);return
                if op in {'diary/confirm_delete','diary/reject_delete','diary/pending_deletions'} and not await interactive(hass,connection):
                    connection.send_result(msg['id'],{'error':{'code':'forbidden'}});return
                result=await rt.application.execute(hass,connection.context(msg),msg.get('subject'),op,**msg['payload'])
                connection.send_result(msg['id'],result)
            return handle
        websocket_api.async_register_command(hass,factory(operation,command))


async def register_panel(hass):
    import os
    from pathlib import Path as _Path
    from homeassistant.components.http import StaticPathConfig
    from homeassistant.components.panel_custom import async_register_panel
    root=Path(__file__).parent
    images_dir=str(_Path(hass.config.path('hanutrition')) / 'recipe-images')
    os.makedirs(images_dir, exist_ok=True)
    food_images_dir=str(_Path(hass.config.path('hanutrition')) / 'food-images')
    os.makedirs(food_images_dir, exist_ok=True)
    await hass.http.async_register_static_paths([StaticPathConfig('/hanutrition-static',str(root/'frontend'),False),StaticPathConfig('/hanutrition-brand',str(root/'brand'),True),StaticPathConfig('/hanutrition-recipe-images',images_dir,False),StaticPathConfig('/hanutrition-food-images',food_images_dir,False)])
    await async_register_panel(hass,'hanutrition','hanutrition-panel',sidebar_title='HANutrition',sidebar_icon='mdi:food-apple',module_url='/hanutrition-static/panel.js?v=5',require_admin=False)
