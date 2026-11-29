from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import password_hasher, require_role
from app.models import User
from fastapi import HTTPException


def test_register_login_and_password_storage(client, db, account):
    user, headers = account('Dev@example.com')
    assert user['role'] == 'user'
    assert 'password_hash' not in user
    stored = db.scalar(select(User))
    assert stored.email == 'dev@example.com'
    assert stored.password_hash.startswith('$argon2id$')
    assert password_hasher.verify('a-long-test-password', stored.password_hash)
    assert client.get('/api/v1/incidents', headers=headers).status_code == 200


def test_registration_guards(client, account):
    data = {'email': 'dev@example.com', 'password': 'a-long-test-password', 'invite_code': 'wrong-code'}
    assert client.post('/api/v1/auth/register', json=data).status_code == 403
    account()
    data['invite_code'] = get_settings().registration_invite_code.get_secret_value()
    data['email'] = 'DEV@example.com'
    assert client.post('/api/v1/auth/register', json=data).status_code == 409
    data['role'] = 'admin'
    assert client.post('/api/v1/auth/register', json=data).status_code == 422


@pytest.mark.parametrize('email,password', [('dev@example.com', 'wrong-password'), ('absent@example.com', 'any-password')])
def test_invalid_login(client, account, email, password):
    account()
    response = client.post('/api/v1/auth/login', json={'email': email, 'password': password})
    assert response.status_code == 401
    assert response.headers['www-authenticate'] == 'Bearer'


@pytest.mark.parametrize('kind', ['expired', 'wrong_key', 'wrong_audience', 'missing_exp', 'unknown_user', 'bad_subject', 'bad_issuer'])
def test_invalid_jwt(client, account, kind):
    user, _ = account()
    now = datetime.now(timezone.utc)
    payload = {'sub': user['id'], 'iat': now, 'exp': now + timedelta(minutes=10), 'iss': 'incidentai', 'aud': 'incidentai-api'}
    key = get_settings().jwt_secret.get_secret_value()
    if kind == 'expired':
        payload['exp'] = now - timedelta(seconds=1)
    elif kind == 'wrong_key':
        key = 'another-signing-key-of-sufficient-length'
    elif kind == 'wrong_audience':
        payload['aud'] = 'another-api'
    elif kind == 'missing_exp':
        del payload['exp']
    elif kind == 'unknown_user':
        payload['sub'] = str(uuid4())
    elif kind == 'bad_subject':
        payload['sub'] = 'not-a-uuid'
    else:
        payload['iss'] = 'another-issuer'
    token = jwt.encode(payload, key, algorithm='HS256')
    assert client.get('/api/v1/incidents', headers={'Authorization': f'Bearer {token}'}).status_code == 401


@pytest.mark.parametrize('headers', [{}, {'Authorization': 'Bearer broken'}, {'Authorization': 'Basic abc'}])
def test_missing_or_malformed_auth(client, headers):
    assert client.get('/api/v1/incidents', headers=headers).status_code == 401


def test_role_guard():
    with pytest.raises(HTTPException) as error:
        require_role('admin')(User(role='user'))
    assert error.value.status_code == 403
    assert require_role('admin')(User(role='admin')).role == 'admin'


def test_validation_does_not_echo_secrets(client):
    secret = 'shortsecret'
    response = client.post('/api/v1/auth/register', json={'email': 'invalid', 'password': secret, 'invite_code': 'private-invite'})
    assert response.status_code == 422
    assert secret not in response.text
    assert 'private-invite' not in response.text
