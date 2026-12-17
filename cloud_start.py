"""Render startup: create the first administrator only on an empty database."""
import os,sys
import storage as S

def bootstrap():
    if not S.CLOUD or not S.DATABASE_URL:
        raise RuntimeError('Cloud startup requires production mode and a PostgreSQL DATABASE_URL.')
    S.init()
    if S.admin_count():
        return
    email=os.environ.get('HANDA_ADMIN_EMAIL','')
    pw=os.environ.get('HANDA_ADMIN_PASSWORD','')
    if not email or not pw:
        raise RuntimeError('Set HANDA_ADMIN_EMAIL and HANDA_ADMIN_PASSWORD in Render Environment to create the initial admin.')
    try:
        S.create_user(email,pw,'regional',actor='cloud-setup',must_change=True,first_only=True)
    except ValueError:
        # A concurrent deployment may have created the account already.
        if not S.admin_count():raise
    print('First administrator is ready. Change the temporary password after signing in.',flush=True)

if __name__=='__main__':
    try:
        bootstrap()
    except ValueError as exc:
        print('Cloud setup failed:',exc,file=sys.stderr)
        sys.exit(1)
    except Exception:
        # Never log the secret database URI or environment values.
        print('Cloud setup failed. Check the database connection, encryption, and administrator environment settings.',file=sys.stderr)
        sys.exit(1)
    # Do not pass the temporary administrator password to worker processes.
    os.environ.pop('HANDA_ADMIN_PASSWORD',None)
    port=os.environ.get('PORT','10000')
    os.execvp('gunicorn',['gunicorn','--bind','0.0.0.0:'+port,'--workers','1','--threads','4','--timeout','90','--access-logfile','-','--access-logformat','%(h)s %(m)s %(U)s %(s)s %(D)s','app:application'])
