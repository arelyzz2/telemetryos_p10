from tests.conftest import metric


def test_legacy_health(client):
    assert client.get('/health').json()['status'] == 'ok'


def test_sustained_memory_disk(client):
    for i in range(3):
        r = client.post('/api/metrics', json=metric(memory_percent=86, disk_percent=91)).json()
        assert len(r['alerts_created']) == (2 if i == 2 else 0)
    assert client.post('/api/metrics', json=metric(memory_percent=86, disk_percent=91)).json()['alerts_created'] == []
    client.post('/api/metrics', json=metric())
    assert client.get('/api/alerts?resolved=false').json()['data'] == []


def test_health_does_not_expose_path(client):
    assert 'path' not in client.get('/health').json()['database']
