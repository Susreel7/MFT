import yaml
from kiteconnect import KiteConnect, KiteTicker

with open('/app/config/credentials.yaml') as f:
    creds = yaml.safe_load(f)

z = creds.get('zerodha', {})
api_key = z['api_key']
access_token = z['access_token']

print(f'API Key: {api_key}')
print(f'Access Token: {access_token[:15]}...')

# Test REST API
kite = KiteConnect(api_key=api_key)
kite.set_access_token(access_token)
profile = kite.profile()
print(f'REST API OK - User: {profile["user_name"]}')

# Test WebSocket auth
print('Testing WebSocket connection...')
def on_connect(ws, response):
    print('WebSocket connected!')
    ws.close()

def on_error(ws, code, reason):
    print(f'WebSocket error: {code} - {reason}')
    
ticker = KiteTicker(api_key, access_token)
ticker.on_connect = on_connect
ticker.on_error = on_error
ticker.connect()
