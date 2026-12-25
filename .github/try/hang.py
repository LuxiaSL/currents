"""Linux, as root: a running node whose tokio threads are held for good (ptrace), as a lock that never comes free would
hold them. hang.py RELEASEDIR WORK. Homes of its own."""
import ctypes,os,re,subprocess,sys,threading,time
sys.argv=[sys.argv[0],sys.argv[1],'-','none','0',sys.argv[2]]
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'trial.py')).read()
exec(compile(src[:src.index("A=Home('ada'")],'trial.py','exec'))
A=Home('ada',1,new); B=Home('bob',2,new); hs=[A,B]; ends=[]
libc=ctypes.CDLL(None,use_errno=True)
class Hold:
    def __init__(s,pid):
        s.pid,s.on=pid,True; s.ready=threading.Event(); s.t=threading.Thread(target=s.run,daemon=True); s.t.start(); s.ready.wait(20)
    def run(s):
        names={}
        for t in os.listdir('/proc/%d/task'%s.pid):
            n=open('/proc/%d/task/%s/comm'%(s.pid,t)).read().strip(); names[n]=names.get(n,0)+1
            if n.startswith('tokio'):
                if libc.ptrace(0x4206,int(t),None,None): print('seize',t,os.strerror(ctypes.get_errno()))
                libc.ptrace(0x4207,int(t),None,None); os.waitpid(int(t),0x40000000)
        print('threads of the node:',names,flush=True); s.ready.set()
        while s.on:
            try: os.waitpid(-1,0x40000001)
            except ChildProcessError: pass
            time.sleep(.2)
def program(h,*c):
    f=open(work+'/%s-%d.out'%(h.name,len(ends)),'w+b'); p=subprocess.Popen(list(c),env=h.env,cwd=h.dir,stdin=subprocess.DEVNULL,stdout=f,stderr=f,start_new_session=True); ends.append(p); return f.name
def wait(what,f,limit):
    t=time.time()
    while time.time()-t<limit:
        if f(): ok('%s (%d s)'%(what,time.time()-t),True); return True
        time.sleep(1)
    ok('%s, not within %d s'%(what,limit),False)
def env_of(pid): return re.findall(rb'CURRENTS_RESTARTED=(\d+)',open('/proc/%d/environ'%pid,'rb').read())
def text(f): return open(f,errors='replace').read()
try:
    for h in hs: h.install(new)
    A.run('currents','start','ada','--api',A.api,'--listen',A.udp,'--no-relay','--no-notify')
    B.run('currents','join',re.search(r'\bim1\S+',A.run('currents','invite','--name','bob'))[0],'--api',B.api,'--listen',B.udp,'--no-notify')
    letters(hs,'first'); arrive(hs,'first',120)
    say='i=0; while true; do i=$((i+1)); echo tick $i $$; sleep 2; done'
    a=program(A,'currents','--as','ada','live','open','beat','--to','bob','--again','--','/bin/bash','-c',say)
    time.sleep(3); program(B,'currents','--as','bob','live','join','ada/beat','--again','--','/bin/bash','-c','while read -r l; do echo "$l" >> got.txt; done'); b=B.dir+'/got.txt'; open(b,'w').close()
    w=program(B,'currents','--as','bob','watch','--mine')
    wait('the live connection runs',lambda:'tick' in text(b),60); print(text(a)[-400:],text(b)[-200:])
    pid=B.pid(); print('##### bob\'s node',pid,'hangs from',time.strftime('%X'),flush=True); mark=len(B.log()); hold=Hold(pid); t0=time.time()
    B.env['PYTHONUNBUFFERED']='1'
    o=B.run('currents','--as','bob','send','--to','ada','written into the hang',ok=False); print('a letter written into the hang (%d s): %s'%(time.time()-t0,o[-300:]),flush=True)
    A.mail('send','--to','bob','meanwhile from ada to bob')
    wait('the node has started itself anew',lambda: env_of(pid)==[b'1'],900); hold.on=False
    print('after',int(time.time()-t0),'s; the same process:',B.pid()==pid,flush=True); ok('the same process number',B.pid()==pid)
    n=len(text(b)); wait('bob gets what came meanwhile',lambda:'meanwhile from ada to bob' in B.mail('read','--to-me','--latest','20','--peek',ok=False),120)
    o=B.mail('send','--to','ada','written into the hang'); print(o)
    wait('ada has the letter written into the hang',lambda:'written into the hang' in A.mail('read','--to-me','--latest','20','--peek',ok=False),120)
    ok('and has it once',A.mail('read','--to-me','--latest','20','--peek').count('written into the hang')==1)
    wait('the live connection runs again by itself',lambda:'tick' in text(b)[n:],900); print(text(a)[-600:]); print(text(b)[-500:])
    wait('bob\'s watch goes on by itself',lambda:'meanwhile from ada to bob' in text(w),120); print(text(w)[-600:])
    print('--- log of bob'); print('\n'.join(x[:260] for x in B.log()[mark:].splitlines()[:40]))
    ok('one start line, no repeated restart',env_of(pid)==[b'1'])
except BaseException as e: ok('exception '+repr(e)[:1500],False)
finally:
    for p in ends:
        if p.poll() is None: p.terminate()
    for h in hs:
        try: h.stop(); print(h.name,'node ended')
        except Exception as e: print(h.name,'stop:',repr(e))
    print('RESULT','BAD '+str(bad) if bad else 'ALL OK')
sys.exit(bool(bad))
