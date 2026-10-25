import re, sys, numpy as np, importlib.util
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0,r"tools")
src=open("tools/make_sfx.py",encoding="utf-8").read()
# expose the internal layer sums by instrumenting main(): easiest is to copy the
# layer blocks out and run them standalone.
ns={}
exec(compile(src.split("def main():")[0],"mk","exec"),ns)
env=ns["env"]; shape=ns["shape"]; bell=ns["bell"]; SR=ns["SR"]; tone=ns["tone"]
n=int(3.10*SR); t=np.arange(n)/SR; PRE=0.090; tt=t-PRE
rng=np.random.default_rng(2026)
pin=np.clip(t/PRE,0,1); win=(t<PRE+0.004).astype(np.float64)
inhale=shape(rng.standard_normal(n),lo=280,hi=3400,order=2); inhale*=(pin**2.2)*win
gl=68.0+46.0*pin
inhale+=np.sin(2*np.pi*np.cumsum(gl)/SR)*(pin**2.6)*win*0.65
inhale*=0.34
hit=np.zeros(n)
cr=shape(rng.standard_normal(n),lo=420,hi=4200,order=2)
cr*=env(tt,[(0.0,0.0),(0.003,1.0),(0.030,0.30),(0.14,0.0)]); hit+=cr*0.55
hit+=tone(t,78.0+6.0*np.clip(tt,0,1),tt,0.170,1.00)
hit+=tone(t,116.0+9.0*np.clip(tt,0,1),tt,0.082,0.52)
hit+=tone(t,np.full(n,46.0),tt,0.130,0.46)
hit*=0.90
stone=shape(rng.standard_normal(n),lo=90,hi=460,order=2)
stone*=env(tt,[(-0.09,0.0),(0.0,1.00),(0.35,0.62),(0.95,0.30),(1.90,0.09),(2.95,0.0)])
stone*=0.52
glide=42.0+19.0*np.clip(tt/1.15,0,1)**1.3
press=np.sin(2*np.pi*np.cumsum(glide)/SR)*env(tt,[(-0.09,0.0),(0.0,0.72),(0.40,0.50),(1.05,0.22),(1.90,0.07),(2.75,0.0)])
press+=shape(rng.standard_normal(n),lo=26,hi=95,order=2)*env(tt,[(-0.09,0.0),(0.0,0.85),(0.55,0.55),(1.30,0.20),(2.20,0.06),(2.90,0.0)])*0.42
press*=0.52
tide=shape(rng.standard_normal(n),lo=170,hi=1400,order=2)
tide*=1.0+0.22*np.sin(2*np.pi*0.7*t)
tide*=env(tt,[(-0.09,0.0),(0.0,0.50),(0.30,0.46),(0.90,0.26),(1.70,0.09),(2.80,0.0)])
tide*=0.28
res=np.zeros(n); stretch=1.0+0.012*np.clip(tt/1.3,0,1); vib=1.0+0.0016*np.sin(2*np.pi*4.5*t)
renv=env(tt,[(-0.09,0.0),(0.0,0.78),(0.28,0.72),(0.95,0.34),(1.70,0.14),(2.60,0.0)])
for f0,g,dec in ((88.0,0.60,1.10),(132.0,0.30,0.80),(176.0,0.16,0.60)):
    p=2*np.pi*np.cumsum(f0*stretch*vib)/SR
    res+=np.sin(p)*g*renv*np.exp(-np.maximum(tt,0)/dec)
res*=0.42

def rms_env(x,w=0.05):
    out=[]
    for i in range(0,len(x),int(w*SR)):
        s=x[i:i+int(w*SR)]
        if len(s)<200: break
        out.append(20*np.log10(np.sqrt((s.astype(np.float64)**2).mean())+1e-12))
    return out

layers={"inhale":inhale,"hit":hit,"stone":stone,"press":press,"tide":tide,"res":res}
print("peak of each layer:", {k:round(float(np.abs(v).max()),3) for k,v in layers.items()})
print("\n50ms RMS envelope per layer (dB):")
hdr="  time  " + "".join("%8s"%k for k in layers)+"     sum"
print(hdr)
envs={k:rms_env(v) for k,v in layers.items()}
for i in range(0,16):
    tm=i*0.05
    row="  %4.2f  "%tm
    for k in layers:
        row+="%8.1f"%envs[k][i]
    s=envs["inhale"][i] if i<len(envs["inhale"]) else -99
    row+="%8.1f"%max(envs["inhale"][i],max(envs[k][i] for k in ("hit","stone","press","tide","res")))
    print(row)
