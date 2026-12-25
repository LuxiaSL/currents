"""Trial of release files: trial.py NEWDIR OLDDIR|- MODE SECONDS WORK
MODE freeze: the peers are stopped with SIGSTOP. link / gone: Linux, network namespaces; the link goes down / is deleted.
OLDDIR: a third home runs that release. Ends only the nodes it started, by number."""
import os,re,signal,subprocess,sys,time
new,old,mode,secs,work=sys.argv[1:6]; secs=int(secs); me=os.path.dirname(os.path.abspath(__file__)); bad=[]
mac=sys.platform=='darwin'; net=mode in('link','gone'); os.makedirs(work,exist_ok=True)
def ok(what,v): print('=====',what,'OK' if v else 'BAD',flush=True); v or bad.append(what)
def sh(c): print('$',c,flush=True); subprocess.run(c,shell=True,check=True)
class Home:
    def __init__(s,name,i,rel):
        s.name,s.i,s.rel,s.proc=name,i,rel,None; s.dir=work+'/'+name; os.makedirs(s.dir+'/tmp',exist_ok=True)
        s.api='127.0.0.1:2411%d'%i; s.udp=('10.77.0.%d:2412%d' if net else '127.0.0.1:2412%.0s%d')%(i,i)
        s.env={'HOME':s.dir,'TMPDIR':s.dir+'/tmp','PATH':me+'/stub:'+s.dir+'/.local/bin:'+os.path.dirname(sys.executable)+':/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin','LANG':'C.UTF-8','USER':name,'CURRENTS_URL':'http://'+s.api}
    def cmd(s,c): return (['ip','netns','exec','n%d'%s.i] if net else ['/usr/bin/sandbox-exec','-f',me+'/guard.sb'] if mac else [])+list(c)
    def run(s,*c,ok=True,out=False):
        p=subprocess.run(c if out and net else s.cmd(c),env=s.env,cwd=s.dir,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=240); o=p.stdout+p.stderr
        if ok and p.returncode: raise RuntimeError('%s: %s rc %d\n%s'%(s.name,c[:3],p.returncode,o[-1500:]))
        return o
    def mail(s,*a,**k): return s.run('currents','--as',s.name,*a,**k)
    def install(s,rel): s.run('/bin/bash',rel+'/install.sh','--from',rel,out=True); print(s.name,s.run('currents-node','--version').strip(),flush=True)
    node=property(lambda s:s.dir+'/.currents/node')
    def pid(s):
        n=int(open(s.node+'/node.pid').read()); a=subprocess.run(['ps','-ww','-o','args=','-p',str(n)],capture_output=True,text=True).stdout
        return n if s.dir in a else None
    def stop(s):
        n=s.pid()
        if not n: return
        os.kill(n,signal.SIGCONT); os.kill(n,signal.SIGTERM)
        for _ in range(150):
            if s.proc: s.proc.poll()
            if not s.pid(): return
            time.sleep(.1)
        raise RuntimeError(s.name+': node stays')
    def start(s):
        log=open(s.node+'/node.log','ab'); s.proc=subprocess.Popen(s.cmd([s.dir+'/.local/bin/currents-node','run',s.node+'/config.json']),env=s.env,cwd=s.dir,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
        time.sleep(1); open(s.node+'/node.pid','w').write(str(s.proc.pid)); time.sleep(2)
    def log(s): return re.sub(r'\x1b\[[0-9;]*m','',open(s.node+'/node.log',errors='replace').read())
def pairs(hs): return [p for h in hs[1:] for p in((hs[0],h),(h,hs[0]))] # guests of ada's network know her, not each other
def letter(a,b,tag):
    for k in range(45):
        try: return a.mail('send','--to',b.name,'%s from %s to %s'%(tag,a.name,b.name))
        except RuntimeError as e:
            if k==44: raise
            print('not yet:',str(e).splitlines()[1][:110],flush=True); time.sleep(4)
def letters(hs,tag):
    for a,b in pairs(hs): letter(a,b,tag)
def arrive(hs,tag,limit):
    t=time.time(); want={(a.name,b) for a,b in pairs(hs)}
    while want and time.time()-t<limit:
        for h in hs:
            if any(b is h for _,b in want):
                o=h.mail('read','--to-me','--latest','60','--peek',ok=False); want-={(a,b) for a,b in want if b is h and '%s from %s to %s'%(tag,a,b.name) in o}
        time.sleep(2)
    ok('%s: all arrive (%d s)%s'%(tag,time.time()-t,' missing '+str([(a,b.name) for a,b in want]) if want else ''),not want)
A=Home('ada',1,new); B=Home('bob',2,new); hs=[A,B]
if old!='-': C=Home('cyd',3,old); hs.append(C)
try:
    if net:
        sh('ip link add br77 type bridge && ip link set br77 up')
        def plug(h): sh('ip link add v{0} type veth peer name e0 netns n{0} && ip link set v{0} master br77 up && ip -n n{0} addr add 10.77.0.{0}/24 dev e0 && ip -n n{0} link set e0 up'.format(h.i))
        for h in hs: sh('ip netns add n%d && ip -n n%d link set lo up'%(h.i,h.i)); plug(h)
    for h in hs: h.install(h.rel)
    A.run('currents','start','ada','--api',A.api,'--listen',A.udp,'--no-relay','--no-notify')
    for h in hs[1:]:
        inv=re.search(r'\bim1\S+',A.run('currents','invite','--name',h.name))[0]
        h.run('currents','join',inv,'--api',h.api,'--listen',h.udp,'--no-notify')
    letters(hs,'first')
    arrive(hs,'first',120)
    marks={h:len(h.log()) for h in hs}; print('##### the network goes,',mode,time.strftime('%X'),flush=True)
    others=hs[1:]
    if mode=='freeze':
        
        for h in others: os.kill(h.pid(),signal.SIGSTOP)
    elif mode=='link': sh('ip -n n1 link set e0 down')
    else: sh('ip -n n1 link del e0')
    time.sleep(5)
    if mode=='freeze':
        for h in others: A.mail('send','--to',h.name,'meanwhile from ada to '+h.name)
    else: letters(hs,'meanwhile')
    time.sleep(secs); o=A.mail('sent',ok=False); print(o[-700:]); ok('ada answers its agents while alone','bob' in o and 'rror' not in o)
    if mode=='freeze':
        for h in others: os.kill(h.pid(),signal.SIGCONT)
        for h in others: h.mail('send','--to','ada','meanwhile from %s to ada'%h.name)
    elif mode=='link': sh('ip -n n1 link set e0 up')
    else: plug(A)
    print('##### the network is back',time.strftime('%X'),flush=True)
    arrive(hs,'meanwhile',240); letters(hs,'after'); arrive(hs,'after',120)
    for h in hs:
        o=h.mail('read','--to-me','--latest','60','--peek',ok=False)
        for tag in('first','meanwhile','after'): ok('%s has each %r letter once'%(h.name,tag),all(o.count('%s from %s to %s'%(tag,a.name,h.name))==1 for a,b in pairs(hs) if b is h))
        print('--- log of',h.name); print('\n'.join(x[:260] for x in h.log()[marks[h]:].splitlines()[-25:]),flush=True)
    said='opening the connection to them anew' in A.log()[marks[A]:]; print('ada opened its network anew:',said)
    if 'currents-node 0.5.2' in A.run('currents-node','--version') and secs>640: ok('the log says that the network is opened anew',said)
    if old!='-':
        print('##### cyd goes to the new release'); C.stop(); C.install(new); C.start(); letters(hs,'upgraded'); arrive(hs,'upgraded',150)
except BaseException as e: ok('exception '+repr(e)[:1500],False)
finally:
    for h in hs:
        try: h.stop()
        except Exception as e: print(h.name,'stop:',repr(e))
    print('RESULT','BAD '+str(bad) if bad else 'ALL OK')
sys.exit(bool(bad))
