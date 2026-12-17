"""Project HANDA independent WSGI web service.
No ChatGPT integration. Sign in with administrator-approved local accounts.
"""
import os, json, secrets, hmac, logging, sys
from pathlib import Path
from urllib.parse import parse_qs,urlencode,quote,urlsplit
from http.cookies import SimpleCookie
from http import HTTPStatus
from wsgiref.simple_server import make_server, WSGIServer
from socketserver import ThreadingMixIn
import views as V
import storage as S

BASE=Path(__file__).resolve().parent
S.init()
def public_url():
    url=(os.environ.get('HANDA_PUBLIC_URL') or os.environ.get('RENDER_EXTERNAL_URL') or 'http://localhost:'+os.environ.get('PORT','8774')).rstrip('/')
    x=urlsplit(url)
    if x.scheme not in ('http','https') or not x.hostname or x.username or x.password or x.path or x.query or x.fragment:
        raise RuntimeError('HANDA_PUBLIC_URL must be a valid site origin, without a path.')
    if S.CLOUD and x.scheme!='https':
        raise RuntimeError('Production requires an HTTPS HANDA_PUBLIC_URL.')
    return url
PUBLIC=public_url()
SECURE=PUBLIC.startswith('https://')
MAX_BODY=2*1024*1024
COOKIE_NAME='handa_session'
FLOW_COOKIE='handa_login_csrf'
log=logging.getLogger('handa')
def response(body='',status=200,content_type='text/html; charset=utf-8',headers=()):
    if isinstance(body,str):body=body.encode('utf-8')
    base=[('Content-Type',content_type),('Content-Length',str(len(body))),('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),('Referrer-Policy','same-origin'),('X-Frame-Options','DENY'),('Content-Security-Policy',"default-src 'self'; script-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")]
    if SECURE:base.append(('Strict-Transport-Security','max-age=31536000'))
    if status==204:base=[(k,v) for k,v in base if k!='Content-Length']
    return status,base+list(headers),body
def redirect(location,headers=(),status=303):return response('',status,headers=[('Location',location),*headers])
def cookie(name,value,max_age):
    c=SimpleCookie();c[name]=value
    c[name]['path']='/';c[name]['httponly']=True;c[name]['samesite']='Lax';c[name]['max-age']=max_age
    if SECURE:c[name]['secure']=True
    return ('Set-Cookie',c[name].OutputString())
def cookies(env):
    try:c=SimpleCookie(env.get('HTTP_COOKIE',''));return {k:v.value for k,v in c.items()}
    except Exception:return {}
def form(env):
    try:n=int(env.get('CONTENT_LENGTH') or 0)
    except ValueError:raise ValueError('Invalid form size.')
    if not n or n>MAX_BODY:raise ValueError('Invalid form size.')
    if not env.get('CONTENT_TYPE','').startswith('application/x-www-form-urlencoded'):raise ValueError('Invalid form content.')
    return parse_qs(env['wsgi.input'].read(n).decode('utf-8'),keep_blank_values=True,max_num_fields=10000)
def pick(q,k,default=''):return q.get(k,[default])[0]
def csrf_input(u):return '<input type="hidden" name="csrf" value="'+V.e(u['csrf'])+'">'
def check_origin(env):
    origin=env.get('HTTP_ORIGIN')
    allowed_origins={PUBLIC}
    if PUBLIC.startswith('http://localhost:') and os.environ.get('HANDA_ENV')!='production':
        allowed_origins.add(PUBLIC.replace('localhost','127.0.0.1',1))
    if origin and origin not in allowed_origins:raise PermissionError('Cross-origin form request rejected.')
    if env.get('HTTP_SEC_FETCH_SITE')=='cross-site':raise PermissionError('Cross-origin form request rejected.')
def check_csrf(env,q,u):
    check_origin(env)
    if not hmac.compare_digest(pick(q,'csrf').encode(),u['csrf'].encode()):raise PermissionError('Invalid or expired form. Refresh and try again.')
def login_page(message='',status=200,token=''):
    # Reuse a valid login token until sign-in, so another browser tab cannot
    # invalidate a pending form merely by visiting the sign-in page.
    if len(token)!=43 or not all(c.isascii() and (c.isalnum() or c in '-_') for c in token):
        token=secrets.token_urlsafe(32)
    buttons=f'''<form method="post" action="/login" class="login-actions">
    <input type="hidden" name="csrf" value="{V.e(token)}">
    <div class="control"><label for="email">Email address</label><input id="email" name="email" type="email" autocomplete="username" required maxlength="254" placeholder="Enter your approved email"></div>
    <div class="control"><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required maxlength="256" placeholder="Enter your password"></div>
    <button type="submit" class="btn primary">Sign in</button></form>'''
    html=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Project HANDA | Sign in</title><link rel="stylesheet" href="/style.css"></head><body class="login-body"><main class="login-shell"><section class="login-brand"><div class="brand-mark">H</div><div class="eyebrow">DEPARTMENT OF EDUCATION · REGION I</div><h1>Project HANDA</h1><p>Comprehensive School Readiness, Resource, and Technical Assistance Needs Assessment.</p><div class="login-rule"></div><p>School-level evidence for regional monitoring and technical assistance.</p></section><section class="login-panel"><div class="eyebrow">AUTHORIZED PERSONNEL</div><h2>Sign in to your account</h2><p class="sub">Use the email and password assigned or approved by the Regional Office.</p>{'<div class="notice warn">Regional School Readiness Monitoring System — authorized personnel only.</div>' if S.CLOUD else ''}{'<div class="notice warn">'+V.h(message)+'</div>' if message else ''}{buttons}<p class="footertext">Need an account or password reset? Contact the Project HANDA administrator.</p></section></main></body></html>'''
    return response(html,status,headers=[cookie(FLOW_COOKIE,token,600)])
def full(u,title,path,content,status=200):
    return response(V.layout(title,path,('<div class="notice warn"><strong>Project HANDA – Regional School Readiness Monitoring System.</strong> Official data collection is subject to office approval.</div>' if S.CLOUD else '')+content,u,u['csrf']),status)
def fail(u,message,status=400):
    if not u:return login_page(message,status)
    return full(u,'Unable to complete request','',V.top('Unable to complete request','Review the message below.',V.action('/','Back to overview'))+'<div class="notice warn">'+V.h(message)+'</div>',status)
def allowed(u):
    if u['role']!='regional':raise PermissionError('Only Regional Office administrators may manage access.')
def password_fields(label='Temporary password',required=True):
    req='required minlength="15"' if required else 'minlength="15"'
    return f'<div class="control"><label>{V.h(label)}</label><input type="password" name="password" autocomplete="new-password" maxlength="256" {req}></div><div class="control"><label>Confirm password</label><input type="password" name="confirm" autocomplete="new-password" maxlength="256" {req}></div>'
def get_password(q):
    pw=pick(q,'password')
    if pw!=pick(q,'confirm'):raise ValueError('The passwords do not match.')
    return pw
def user_page(u,message=''):
    body=V.top('Manage Users','Create approved accounts and assign Regional Office or SDO permissions.',V.action('/','Back to dashboard'))
    if message:body+='<div class="notice">'+V.h(message)+'</div>'
    options=V.options(S.SDOS,'','Select SDO for division user')
    body+=V.card('Create personnel account','Use the person’s approved email address and a temporary passphrase of at least 15 characters. Give it to the user privately; they must change it at their first sign-in.',
        '<form method="post" action="/users" class="formfields">'+csrf_input(u)+
        '<input type="hidden" name="action" value="create"><div class="control"><label>Email address</label><input type="email" name="email" required maxlength="254" placeholder="name@deped.gov.ph"></div>'+
        '<div class="control"><label>Role</label><select name="role"><option value="sdo">SDO personnel</option><option value="regional">Regional Office administrator</option></select></div>'+
        '<div class="control"><label>Assigned division</label><select name="sdo">'+options+'</select></div>'+password_fields()+'<div class="actions" style="align-self:end"><button class="btn primary" type="submit">Create account</button></div></form>')
    rows=[]
    for x in S.get_users():
        rows.append([V.h(x['email'])+(' <span class="pill">You</span>' if x['id']==u['id'] else ''),V.h('Regional Office' if x['role']=='regional' else 'SDO personnel'),V.h(x['sdo'] or 'All divisions'),V.h(('Password change required' if x['must_change'] else 'Active') if x['active'] else 'Revoked'),V.action('/users/edit?id='+quote(x['id']),'Edit access') if x['id']!=u['id'] else 'Current account'])
    body+=V.card('Approved personnel','Revoked accounts lose access. Administrators can also reset passwords.',V.table(['Email','Role','Scope','Status','Action'],rows))
    return body+V.card('Audit history','Review sign-ins, account changes, and record changes.',V.action('/audit','View activity log'))
def edit_user_page(u,other):
    role=V.options(['regional','sdo'],other['role'],'Select role')
    sdos=V.options(S.SDOS,other['sdo'],'All divisions / select SDO')
    active=V.options(['Active','Revoked'],'Active' if other['active'] else 'Revoked','Select')
    return V.top('Edit user access',other['email'],V.action('/users','Back to users'))+V.card('Permissions','Changing permissions ends active sessions. To reset a password, enter and confirm a new temporary password; otherwise leave both password fields empty.',
        '<form method="post" action="/users" class="formfields">'+csrf_input(u)+'<input type="hidden" name="action" value="update"><input type="hidden" name="id" value="'+V.e(other['id'])+'"><div class="control"><label>Role</label><select name="role" required>'+role+'</select></div><div class="control"><label>Assigned SDO</label><select name="sdo">'+sdos+'</select></div><div class="control"><label>Account status</label><select name="active" required>'+active+'</select></div>'+password_fields('New temporary password (optional)',False)+'<div class="actions" style="align-self:end"><button class="btn primary" type="submit">Save access</button></div></form>')
def password_page(u,message=''):
    body=V.top('Change password','Choose a unique passphrase of at least 15 characters.')
    if u['must_change']:body+='<div class="notice warn">Change your temporary password before accessing school records.</div>'
    if message:body+='<div class="notice warn">'+V.h(message)+'</div>'
    return body+V.card('Account password',u['email'],'<form method="post" action="/password" class="formfields">'+csrf_input(u)+'<div class="control"><label>Current password</label><input name="current" type="password" autocomplete="current-password" required maxlength="256"></div>'+password_fields('New password')+'<div class="actions"><button class="btn primary" type="submit">Change password</button></div></form>')
def handle(env):
    path=env.get('PATH_INFO','/') or '/';method=env.get('REQUEST_METHOD','GET')
    q=parse_qs(env.get('QUERY_STRING',''),max_num_fields=100);params={k:v[0] for k,v in q.items()}
    # Browser-generated icon requests must not render login or replace its CSRF cookie.
    if path=='/favicon.ico' and method in ('GET','HEAD'):
        return response('',204,content_type='image/x-icon')
    if path=='/healthz' and method=='GET':
        return response('ok',content_type='text/plain')
    if path=='/style.css' and method=='GET':return response((BASE/'style.css').read_bytes(),content_type='text/css; charset=utf-8')
    ck=cookies(env);sid=ck.get(COOKIE_NAME,'');u=S.session(sid)
    if path=='/login' and method=='GET':
        return redirect('/password' if u['must_change'] else '/') if u else login_page('Your password was changed. Sign in with the new password.' if params.get('changed')=='1' else '',token=ck.get(FLOW_COOKIE,''))
    if path=='/login' and method=='POST':
        try:check_origin(env)
        except PermissionError:return login_page('This sign-in request was blocked. Open the local website directly in a fresh browser tab and try again.',403)
        fq=form(env)
        csrf=ck.get(FLOW_COOKIE,'')
        if not csrf or not hmac.compare_digest(csrf.encode(),pick(fq,'csrf').encode()):
            return login_page('Refresh the sign-in page and try again.',403)
        user=S.authenticate(pick(fq,'email'),pick(fq,'password'),env.get('REMOTE_ADDR','unknown'))
        if not user:return login_page('Sign-in failed. Check your email and password, contact the administrator, or wait 15 minutes after repeated attempts.',401)
        S.logout(sid);token=S.new_session(user)
        return redirect('/password' if user['must_change'] else '/', [cookie(COOKIE_NAME,token,12*3600),cookie(FLOW_COOKIE,'',0)])
    if not u:return login_page(status=401,token=ck.get(FLOW_COOKIE,'')) if method=='GET' else response('Sign in required.',401,'text/plain')
    if u['must_change'] and path not in ('/password','/logout'):return redirect('/password')
    scope=u['sdo'] if u['role']=='sdo' else None
    if method=='POST':
        fq=form(env);check_csrf(env,fq,u)
        if path=='/logout':
            S.logout(sid);return redirect('/login',[cookie(COOKIE_NAME,'',0)])
        if path=='/password':
            try:
                S.change_password(u,pick(fq,'current'),get_password(fq))
                return redirect('/login?changed=1',[cookie(COOKIE_NAME,'',0)])
            except ValueError as ex:return full(u,'Change password','/password',password_page(u,str(ex)),400)
        if path=='/users':
            allowed(u)
            try:
                if pick(fq,'action')=='create':
                    S.create_user(pick(fq,'email'),get_password(fq),pick(fq,'role'),pick(fq,'sdo'),u['email'],must_change=True)
                elif pick(fq,'action')=='update':
                    if pick(fq,'active') not in ('Active','Revoked'):raise ValueError('Select a valid account status.')
                    S.user_change(u,pick(fq,'id'),pick(fq,'role'),pick(fq,'sdo'),pick(fq,'active')=='Active',get_password(fq))
                else:raise ValueError('Unknown action.')
                return redirect('/users?status=saved')
            except ValueError as ex:return full(u,'Manage Users','/users',user_page(u,str(ex)),400)
        if path=='/save':
            id=pick(fq,'record_id');r=S.record(u,id) if id else None
            if id and not r:return fail(u,'Assessment not accessible.',404)
            try:
                rev=int(pick(fq,'revision')) if id else None
                a=V.parse_answers(fq);S.save(u,a,id or None,rev)
                return redirect('/records')
            except ValueError as ex:
                if id and r and str(r.get('revision'))!=pick(fq,'revision'):
                    return fail(u,'The record was updated by another user. Reopen the assessment before editing.',409)
                return full(u,'Data Entry','/new',V.entry_page(r,str(ex),V.form_recover(fq),u['csrf'],scope),400)
        if path=='/delete':
            S.delete(u,pick(fq,'record_id'),int(pick(fq,'revision')));return redirect('/records')
        return fail(u,'Page not found.',404)
    if method!='GET':return fail(u,'Unsupported request.',405)
    if path=='/password':return full(u,'Change password',path,password_page(u))
    if path=='/users':
        allowed(u);return full(u,'Manage Users',path,user_page(u,'Account saved.' if params.get('status')=='saved' else ''))
    if path=='/users/edit':
        allowed(u);other=S.get_user(params.get('id'))
        if not other or other['id']==u['id']:return fail(u,'Account not accessible.',404)
        return full(u,'Edit user access','/users',edit_user_page(u,other))
    if path=='/audit':
        allowed(u);rows=[[V.h(x[k]) for k in ('happened_at','actor','action','target')] for x in S.audit_entries()]
        return full(u,'Audit history','/users',V.top('Activity Log','Most recent 200 account and assessment events.',V.action('/users','Back to users'))+V.card('Recorded events','Actions and timestamps',V.table(['Time (UTC)','Actor','Action','Target'],rows)))
    if path in ('/edit','/delete'):
        r=S.record(u,params.get('id'))
        if not r:return fail(u,'Assessment not accessible.',404)
        if path=='/edit':return full(u,'Edit School Assessment','/new',V.entry_page(r,csrf=u['csrf'],scope=scope))
        body=V.top('Delete assessment','Confirm permanent deletion of the selected reporting record.',V.action('/records','Cancel'))+V.card('Confirm deletion',str(V.getv(r,'school'))+' · '+str(V.getv(r,'year'))+' · '+str(V.getv(r,'period')),f'<form method="post" action="/delete">{csrf_input(u)}<input type="hidden" name="record_id" value="{V.e(r["id"])}"><input type="hidden" name="revision" value="{r["revision"]}"><button class="btn danger" type="submit">Delete assessment</button></form>')
        return full(u,'Delete assessment','/records',body)
    if path=='/new':return full(u,'Data Entry',path,V.entry_page(csrf=u['csrf'],scope=scope))
    rows=S.records(u)
    if path=='/export.csv':return response(V.export_csv(rows),content_type='text/csv; charset=utf-8',headers=[('Content-Disposition','attachment; filename="Project_HANDA_Assessments.csv"')])
    if path=='/backup.json':return response(json.dumps({'version':1,'records':rows},ensure_ascii=False,indent=2),content_type='application/json; charset=utf-8',headers=[('Content-Disposition','attachment; filename="Project_HANDA_Assessments.json"')])
    if path=='/':title='Regional Overview' if u['role']=='regional' else 'SDO Overview';body=V.overview(rows,params)
    elif path=='/records':title='School Records';body=V.records_page(rows,params)
    elif path=='/ta':title='Technical Assistance';body=V.ta_page(rows,params)
    elif path=='/backup':title='Data & Backup';body=V.backup_page(rows)
    elif path.startswith('/area/') and len(path)==7 and path[-1] in 'ABCDEFG':title=V.SECTIONS[path[-1]]['short'];body=V.area(rows,params,path[-1])
    else:return fail(u,'Page not found.',404)
    if path=='/' and scope:body=body.replace('Regional Overview','SDO Overview',1)
    return full(u,title,path,body)
def application(env,start_response):
    try:status,headers,data=handle(env)
    except PermissionError as ex:
        status,headers,data=response('<html><h1>Access denied</h1><p>'+V.h(ex)+'</p><p><a href="/">Return to dashboard</a></p></html>',403)
    except ValueError as ex:status,headers,data=response('<html><h1>Invalid request</h1><p>'+V.h(ex)+'</p><p><a href="/">Return to dashboard</a></p></html>',400)
    except Exception:
        log.exception('Unhandled application error (request path only)')
        status,headers,data=response('<html><h1>Temporary server error</h1><p>Contact the Regional Office administrator or try again.</p></html>',500)
    start_response(f'{status} {HTTPStatus(status).phrase}',headers)
    return [data]
class LocalServer(ThreadingMixIn,WSGIServer):daemon_threads=True
def run_local():
    import webbrowser,threading
    port=int(os.environ.get('PORT','8774'))
    with make_server('127.0.0.1',port,application,server_class=LocalServer) as srv:
        print(f'Project HANDA is running: http://localhost:{port}\nKeep this window open. Press Ctrl+C to stop.',flush=True)
        threading.Timer(.5,lambda:webbrowser.open(f'http://localhost:{port}/')).start()
        try:srv.serve_forever()
        except KeyboardInterrupt:print('Project HANDA stopped.')
if __name__=='__main__':
    if not S.admin_count():
        print('Run python start.py to create your first administrator.')
        sys.exit(1)
    run_local()
