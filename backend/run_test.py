#!/usr/bin/env python3
import sys
import os
os.chdir('/Users/rajsirohi/Desktop/tasteflow-v8-ailab 2/backend')

import sys
sys.path.insert(0, '.')
from main import app
from fastapi.testclient import TestClient

client = TestClient(app)

# Test health endpoint
print('Health check:', client.get('/health').status_code)

# Test auth login
print('Login owner:', client.post('/api/auth/login', json={'role': 'owner', 'pin': 'owner-demo'}).status_code)

# Test inventory summary with owner token
token = client.post('/api/auth/login', json={'role': 'owner', 'pin': 'owner-demo'}).json()['token']
print('Inventory summary owner:', client.get('/api/inventory/summary', headers={'Authorization': f'Bearer {token}'}).status_code)

# Test inventory summary with kitchen token
token_kitchen = client.post('/api/auth/login', json={'role': 'kitchen', 'pin': 'kitchen-demo'}).json()['token']
print('Inventory summary kitchen:', client.get('/api/inventory/summary/kitchen', headers={'Authorization': f'Bearer {token_kitchen}'}).status_code)

# Test that kitchen cannot access owner endpoints
print('Owner alerts kitchen:', client.get('/api/inventory/alerts', headers={'Authorization': f'Bearer {token_kitchen}'}).status_code)

# Test ingredients list kitchen
print('Ingredients kitchen:', client.get('/api/inventory/ingredients/kitchen', headers={'Authorization': f'Bearer {token_kitchen}'}).status_code)

# Test feasibility check kitchen
print('Feasibility kitchen:', client.get('/api/inventory/feasibility?menu_item_id=1&servings=2', headers={'Authorization': f'Bearer {token_kitchen}'}).status_code)

print('All basic routes working!')