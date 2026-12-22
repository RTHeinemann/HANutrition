"""Disposable synthetic real HA HTTP/WS fixture. Never run on an existing config."""
import asyncio
import os
import json
from pathlib import Path
import sys
sys.path.insert(0,'/config')
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.bootstrap import async_from_config_dict
from homeassistant import loader
from homeassistant.setup import async_setup_component

async def main():
    hass=HomeAssistant('/config');hass.config.skip_pip=True;loader.async_setup(hass)
    assert await async_from_config_dict({'homeassistant':{'name':'HANutrition synthetic review','latitude':0,'longitude':0,'elevation':0,'unit_system':'metric','time_zone':'Europe/Berlin'},'http':{'server_host':'0.0.0.0'},'api':{},'frontend':{},'websocket_api':{}},hass)
    assert await async_setup_component(hass,'hanutrition',{})
    await hass.async_start()
    if not hass.config_entries.async_entries('hanutrition'):
        entry=ConfigEntry(version=1,minor_version=1,domain='hanutrition',title='Synthetic',data={},source='user',unique_id='synthetic',options={},discovery_keys={},subentries_data=[])
        await hass.config_entries.async_add(entry)
    rt=hass.data['hanutrition']['runtime'];state={}
    for name in ['alice','bob','agent']:
        existing=next((u for u in await hass.auth.async_get_users() if u.name=='Synthetic '+name),None)
        user=existing or await hass.auth.async_create_user('Synthetic '+name,group_ids=['system-admin' if name=='bob' else 'system-users'])
        identity=await rt.worker(rt.db.identity,user.id)
        if identity is None:
            subject=None if name=='agent' else await rt.worker(rt.db.create_subject)
            await rt.worker(rt.db.configure_identity,user.id,'technical' if name=='agent' else 'human',subject,{'foods:read','foods:write','diary:read','diary:write','diary:delete','grants:manage'})
            identity=await rt.worker(rt.db.identity,user.id)
        refresh=next((t for t in user.refresh_tokens.values() if t.client_name=='Synthetic review'),None)
        if refresh is None:
            refresh=await hass.auth.async_create_refresh_token(user,client_id='http://127.0.0.1:18125/',token_type='normal' if name!='agent' else 'long_lived_access_token',client_name='Synthetic review',client_icon=None)
        token=hass.auth.async_create_access_token(refresh)
        state[name]=dict(actor=user.id,subject=identity.subject,access_token=token,refresh_token=refresh.token)
    for name in ['newhuman','unknownagent']:
        user=next((u for u in await hass.auth.async_get_users() if u.name=='Synthetic '+name),None)
        user=user or await hass.auth.async_create_user('Synthetic '+name,group_ids=['system-users'])
        refresh=next((t for t in user.refresh_tokens.values() if t.client_name=='Synthetic review'),None)
        if refresh is None:
            refresh=await hass.auth.async_create_refresh_token(user,client_id='http://127.0.0.1:18125/',token_type='normal' if name=='newhuman' else 'long_lived_access_token',client_name='Synthetic review')
        state[name]=dict(actor=user.id,subject=None,access_token=hass.auth.async_create_access_token(refresh),refresh_token=refresh.token)
    from homeassistant.components import websocket_api
    import probatio as vol
    from datetime import datetime,timezone
    @websocket_api.websocket_command({'type':'hn_test/control',vol.Required('operation'):str})
    @websocket_api.async_response
    async def control(hass,connection,msg):
        if connection.user.id!=state['bob']['actor']:
            connection.send_error(msg['id'],'forbidden','forbidden');return
        current=hass.data['hanutrition']['runtime'];op=msg['operation']
        if op.startswith('grant_'):
            scope={'grant_read':'diary:read','grant_write':'diary:write','grant_delete':'diary:delete','grant_foodread':'foods:read','grant_foodwrite':'foods:write'}[op]
            await current.worker(current.db.grant,state['agent']['actor'],state['alice']['subject'],scope,datetime(2999,1,1,tzinfo=timezone.utc));result='granted'
        elif op=='revoke':
            grants=await current.worker(lambda:[r[0] for r in current.db.get_connection().execute('SELECT id FROM access_grants WHERE actor_id=?',(state['agent']['actor'],))])
            for grant in grants:await current.worker(current.db.revoke,grant)
            result='revoked'
        elif op=='reload':
            result=await hass.config_entries.async_reload(hass.config_entries.async_entries('hanutrition')[0].entry_id)
        elif op in {'requester_disable','requester_readonly','requester_restore'}:
            user=await hass.auth.async_get_user(state['agent']['actor'])
            await hass.auth.async_update_user(user,is_active=op!='requester_disable',group_ids=['system-read-only'] if op=='requester_readonly' else ['system-users'])
            if op=='requester_restore':
                # HA deactivation invalidates old tokens. Refresh fixture credentials
                # explicitly; production adapter must never reactivate users.
                refresh=next((t for t in user.refresh_tokens.values() if t.client_name=='Synthetic review'),None)
                if refresh is None:
                    refresh=await hass.auth.async_create_refresh_token(user,client_id='http://127.0.0.1:18125/',token_type='long_lived_access_token',client_name='Synthetic review')
                state['agent'].update(access_token=hass.auth.async_create_access_token(refresh),refresh_token=refresh.token)
                Path('/config/test-auth.json').write_text(json.dumps(state))
            result='updated'
        elif op.startswith('rename_p151:'):
            food=op.split(':',1)[1]
            def rename():
                item=current.db.catalog_get(state['alice']['subject'],food)
                current.db.catalog_update(state['alice']['subject'],food,item['version'],name=item['name']+' renamed')
            await current.worker(rename);result='renamed'
        elif op=='p151_counts':
            result=await current.worker(lambda:{table:current.db.get_connection().execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ('foods','diary_entries')})
        elif op.startswith('deleted_request:'):
            user=await hass.auth.async_create_user('Synthetic removed requester',group_ids=['system-users'])
            subject=await current.worker(current.db.create_subject)
            await current.worker(current.db.configure_identity,user.id,'human',subject,{'diary:read','diary:delete'})
            for scope in ('diary:read','diary:delete'):
                await current.worker(current.db.grant,user.id,state['alice']['subject'],scope,datetime(2999,1,1,tzinfo=timezone.utc))
            from homeassistant.core import Context
            result=await current.application.execute(hass,Context(user_id=user.id),state['alice']['subject'],'diary/delete_proposal',entry_id=op.split(':',1)[1],expected_version=1,idempotency_key='removed-requester')
            await hass.auth.async_remove_user(user)
        elif op in {'clock_future','clock_restore'}:
            # Synthetic fixture clock only; production API has no expiry override.
            import custom_components.hanutrition.diary as diary
            from datetime import timedelta
            class Future(datetime):
                @classmethod
                def now(cls,tz=None):return datetime.now(tz)+timedelta(minutes=11)
            diary.datetime=Future if op=='clock_future' else datetime
            result='clock-set'
        elif op=='proposal_audit':
            result=await current.worker(lambda:[dict(r) for r in current.db.get_connection().execute("SELECT actor_id,operation,object_id,revision,result FROM audit_events WHERE operation IN ('diary:delete_template','diary:confirm_proposal','diary:reject_proposal') ORDER BY rowid")])
        elif op=='inspect':
            result=await current.worker(lambda:dict(entries=current.db.get_connection().execute('SELECT count(*) FROM diary_entries').fetchone()[0],receipt_actor=current.db.get_connection().execute("SELECT actor_id FROM audit_events WHERE operation='diary:create_entry' AND object_id=(SELECT json_extract(result_reference,'$.entry_id') FROM command_receipts WHERE idempotency_key='transport-agent-entry' AND operation='diary/create_entry') LIMIT 1").fetchone()[0],mcp_actor=current.db.get_connection().execute("SELECT (SELECT actor_id FROM audit_events WHERE operation='diary:create_entry' AND object_id=(SELECT json_extract(result_reference,'$.entry_id') FROM command_receipts WHERE idempotency_key='mcp-own-entry' AND operation='diary/create_entry') LIMIT 1)").fetchone()[0]))
        else:result='unknown'
        connection.send_result(msg['id'],result)
    websocket_api.async_register_command(hass,control)
    path=Path('/config/test-auth.json');path.write_text(json.dumps(state));path.chmod(0o600);os.chown(path,int(os.environ.get('HN_TEST_UID','1000')),int(os.environ.get('HN_TEST_GID','1000')))
    Path('/config/ready').write_text('ready')
    await asyncio.Event().wait()

asyncio.run(main())
