"""Run directly on the server to bootstrap an account or recover a password."""
import argparse
from getpass import getpass
import storage as S

def ask_password(email):
    while True:
        pw=getpass('Password (at least 15 characters; typing is hidden): ')
        confirm=getpass('Repeat password: ')
        try:
            if pw!=confirm:raise ValueError('Passwords do not match.')
            S.password_check(pw,email)
            return pw
        except ValueError as exc:print(exc)

def bootstrap(email=None):
    print('\nCreate the first Regional Office administrator.\n')
    while True:
        try:
            email=S.require_email(email or input('Administrator email address: '))
            break
        except ValueError as exc:
            print(exc);email=None
    S.create_user(email,ask_password(email),actor='server-setup',first_only=True)
    print('Administrator account created for '+email+'.')

def main():
    parser=argparse.ArgumentParser(description='Project HANDA server administration')
    parser.add_argument('command',choices=['create-admin','reset-password'])
    parser.add_argument('--email')
    args=parser.parse_args()
    S.init()
    if args.command=='create-admin':
        if S.admin_count():raise ValueError('An administrator already exists. Sign in to Manage Users instead.')
        bootstrap(args.email)
    else:
        email=S.require_email(args.email or input('Account email address: '))
        S.reset_password(email,ask_password(email))
        print('Password reset. Account must change password when signing in.')
if __name__=='__main__':
    try:main()
    except (ValueError,KeyboardInterrupt,EOFError) as exc:
        print('Setup stopped:',exc)
        raise SystemExit(1)
