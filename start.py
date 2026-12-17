"""Simple one-time local setup and launcher. No pip install is required."""
import os
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)

def main():
    import storage as S
    from manage import bootstrap
    S.init()
    if not S.admin_count():bootstrap()
    from app import run_local
    run_local()

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('\nStopped.')
    except (ValueError,OSError,EOFError) as exc:
        print('\nCould not start Project HANDA:',exc)
        raise SystemExit(1)
