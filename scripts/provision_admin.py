"""Operator-only platform admin provisioning. No password in argv or output; no credential files.

Mark an existing Firebase user as platform admin:
    python scripts/provision_admin.py --email ADMIN_EMAIL
Create the Firebase user first (password read from stdin, hidden on a terminal):
    python scripts/provision_admin.py --email ADMIN_EMAIL --create --password-stdin
"""
import argparse, getpass, hashlib, os, sys


def connect(project):
    import firebase_admin
    from firebase_admin import auth
    from google.cloud import firestore
    firebase_admin.initialize_app(options={'projectId': project})
    return auth, firestore.Client(project=project)


def read_password():
    if sys.stdin.isatty():
        return getpass.getpass('New admin password: ')
    return sys.stdin.readline().rstrip('\r\n')


def main(argv=None):
    p = argparse.ArgumentParser(description='Grant platform admin access to a Firebase user.')
    p.add_argument('--email', required=True)
    p.add_argument('--create', action='store_true', help='create the Firebase user first')
    p.add_argument('--password-stdin', action='store_true', help='read the new password from stdin (with --create)')
    a = p.parse_args(argv)
    if a.create != a.password_stdin:
        p.error('--create and --password-stdin must be used together')
    password = None
    if a.create:
        password = read_password()
        if not 8 <= len(password) <= 128:
            raise SystemExit('Password must be 8 to 128 characters')
    auth, db = connect(os.environ['GOOGLE_CLOUD_PROJECT'])
    if a.create:
        try:
            user = auth.create_user(email=a.email, password=password, email_verified=False, disabled=False)
        except auth.EmailAlreadyExistsError:
            raise SystemExit('Firebase user already exists; rerun without --create')
    else:
        try:
            user = auth.get_user_by_email(a.email)
        except auth.UserNotFoundError:
            raise SystemExit('Firebase user not found; create it or use --create --password-stdin')
    password = None
    if user.disabled:
        raise SystemExit('Firebase user is disabled')
    ref = db.collection('platform_admins').document(hashlib.sha256(user.uid.encode()).hexdigest())
    ref.set({'active': True, 'email': user.email})
    print('Platform admin enabled for uid:', user.uid)


if __name__ == '__main__':
    main()
