"""scripts/provision_admin.py with fakes: no Firebase project, no network."""
import hashlib, io
import pytest
from scripts import provision_admin
from test_admin import FakeAuth, FakeDB  # tests/ is on sys.path (rootdir prepend)


@pytest.fixture
def fakes(monkeypatch):
    auth, db = FakeAuth(), FakeDB()
    monkeypatch.setenv('GOOGLE_CLOUD_PROJECT', 'test-project')
    monkeypatch.setattr(provision_admin, 'connect', lambda project: (auth, db))
    return auth, db


def record(db, uid):
    return db.docs.get('platform_admins/' + hashlib.sha256(uid.encode()).hexdigest())


def test_marks_existing_user_as_admin(fakes, capsys):
    auth, db = fakes
    user = auth.add('boss@example.com', 'existing-pass')
    provision_admin.main(['--email', 'boss@example.com'])
    assert record(db, user.uid) == {'active': True, 'email': 'boss@example.com'}
    assert user.uid in capsys.readouterr().out


def test_create_reads_password_from_stdin_and_never_prints_it(fakes, capsys, monkeypatch):
    auth, db = fakes
    monkeypatch.setattr('sys.stdin', io.StringIO('Very-Secret-Pass1\n'))
    provision_admin.main(['--email', 'new@example.com', '--create', '--password-stdin'])
    user = auth.get_user_by_email('new@example.com')
    assert auth.passwords[user.uid] == 'Very-Secret-Pass1'
    assert record(db, user.uid)['active'] is True
    out = capsys.readouterr()
    assert 'Very-Secret-Pass1' not in out.out + out.err


def test_rejects_password_in_argv_and_missing_users(fakes, monkeypatch):
    with pytest.raises(SystemExit):
        provision_admin.main(['--email', 'x@example.com', '--password', 'argv-secret'])
    with pytest.raises(SystemExit):
        provision_admin.main(['--email', 'x@example.com', '--create'])  # stdin flag required
    with pytest.raises(SystemExit, match='not found'):
        provision_admin.main(['--email', 'missing@example.com'])
    monkeypatch.setattr('sys.stdin', io.StringIO('short\n'))
    with pytest.raises(SystemExit, match='8 to 128'):
        provision_admin.main(['--email', 'x@example.com', '--create', '--password-stdin'])
    _, db = fakes
    assert not any(p.startswith('platform_admins/') for p in db.docs)
