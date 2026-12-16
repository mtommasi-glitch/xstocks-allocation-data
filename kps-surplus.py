#!/usr/bin/env python3
# Writes kps_surplus.json: the Advanced Strategies BTC kpsUSD surplus (manual supervised loan
# "Vault borrowing -> kpsUSD"). Runs on a GitHub-hosted runner because the Claude cloud routine
# sandbox cannot reach the Upshift API or public Ethereum RPCs. The routine
# "BTC kpsUSD Surplus Harvest (weekdays)" reads the file from the last github-actions[bot] commit.
# Read-only, public keyless endpoints only.
import json, sys, time, urllib.request as U
VAULT="0x7Dee0120739b7ec048B469939EFB178ADbbB19B2"; SHARE="0xf4f29cd4C06E6ecCCb041D2E1aAB269f42bA2235"; UPS="0x42BA619736B4E1D32b0cF2BeC8D4BdC37f232d5c"
MORPHO="0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb"
PYKBTC="e51f9aaad25d0e755429cf77076b3c2d37cb1228ed81f8a5482f2102c220eef5"
MKTS={PYKBTC:("PYUSD/kBTC",6,8),"15bb2a6af0c909eed19fb1f2ceeead34ecbdcba626de752c6b09389ee14eec32":("RLUSD/kBTC",18,8),"a128dddc761075df9a9a60689f3a41a989b245aad506352c509c0c3a76a9ec6b":("RLUSD/WBTC",18,8)}
V64=VAULT[2:].lower().rjust(64,"0")
RPCS=["https://ethereum-rpc.publicnode.com","https://eth.drpc.org","https://1rpc.io/eth","https://eth.llamarpc.com","https://rpc.ankr.com/eth","https://cloudflare-eth.com"]
RS="https://api.routescan.io/v2/network/mainnet/evm/1/etherscan/api?module=proxy&action=eth_call&tag=latest&to=%s&data=%s"
H={"content-type":"application/json","user-agent":"surplus-check"}
def calls():
    c={"bal":(SHARE,"0x70a08231"+V64),"oracle":("0x007db14ca0d171fa583955fef3917b2b9a95cf18","0xa035b1fe")}
    for i in MKTS:
        c["params_"+i]=(MORPHO,"0x2c3c9157"+i); c["market_"+i]=(MORPHO,"0x5c60e39a"+i); c["pos_"+i]=(MORPHO,"0x93c52062"+i+V64)
    return c
def ethcall(to,data):
    errs=[]
    for rpc in RPCS:
        try:
            r=json.load(U.urlopen(U.Request(rpc,json.dumps({"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":to,"data":data},"latest"]}).encode(),H),timeout=20))
            if r.get("result","0x")!="0x": return r["result"]
            errs.append(rpc+": "+str(r.get("error")))
        except Exception as e: errs.append(rpc+": "+str(e)[:80])
    try:
        r=json.load(U.urlopen(U.Request(RS%(to,data),headers=H),timeout=20))
        if r.get("result","0x")!="0x": return r["result"]
        errs.append("routescan: "+str(r.get("error")))
    except Exception as e: errs.append("routescan: "+str(e)[:80])
    raise RuntimeError("eth_call failed everywhere: "+" | ".join(errs))
def words(h): h=h[2:]; return [int(h[i:i+64],16) for i in range(0,len(h),64)]
args=sys.argv[1:]
if "--urls" in args:  # print the GET URLs to fetch with WebFetch in fallback mode
    out={k:RS%v for k,v in calls().items() if v}
    out["upshift"]=f"https://api.upshift.finance/v1/tokenized_vaults/{UPS}"
    print(json.dumps(out,indent=1)); sys.exit()
raw=json.load(open(args[args.index("--raw")+1])) if "--raw" in args else {}
def get(k):
    if k in raw: return raw[k]
    to,data=calls()[k]; raw[k]=ethcall(to,data); return raw[k]
if "--price" in args: price=float(args[args.index("--price")+1])
else:
    snap=json.load(U.urlopen(U.Request(f"https://api.upshift.finance/v1/tokenized_vaults/{UPS}",headers=H),timeout=20))["historical_snapshots"][-1]
    price=snap["asset_share_ratio"]  # stables (PYUSD/RLUSD/USDC) valued at $1
bal=int(get("bal"),16)/1e6
now=time.time(); debt={}; py=None
for i,(name,ld,cd) in MKTS.items():
    tsa,tss,tba,tbs,last,fee=words(get("market_"+i))[:6]
    _,bsh,col=words(get("pos_"+i))[:3]
    b=bsh*tba/tbs if tbs else 0
    b*=1+0.05*max(now-last,0)/31536000  # accrue interest since lastUpdate at a conservative 5% APR
    if b>0: debt[name]=b/10**ld
    if i==PYKBTC:
        p=words(get("params_"+i)); lltv=p[4]/1e18
        assert hex(p[2])[2:].rjust(40,"0")=="007db14ca0d171fa583955fef3917b2b9a95cf18", "oracle changed"
        op=int(get("oracle"),16)  # loan units per collateral unit, scaled 1e36
        coll=col/10**cd; btc=op/1e36*10**cd/10**ld; pydebt=b/10**ld; liq=(tsa-tba)/10**ld
kps=bal*price; d=sum(debt.values()); s=kps-d
X=int(max(s,0)//100*100)
hf=lambda x: coll*btc*lltv/x if x else None
out=({"kpsShares":round(bal,2),"kpsPrice":round(price,6),"kpsUsdc":round(kps),"debt":{k:round(v) for k,v in debt.items()},"debtTotal":round(d),"surplus":round(s),"borrowPyusd":X,"collateralKbtc":round(coll,2),"btcPrice":round(btc),"hfNow":round(hf(pydebt),3),"hfAfter":round(hf(pydebt+X),3),"ltvAfter":round((pydebt+X)/(coll*btc)*100,2),"marketLiquidity":round(liq),"wbtcOut":round(X/btc,3)})
out["fetchedAt"]=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())
out["source"]="github-actions kps-surplus.py"
# write-time self-check: never publish an incomplete or nonsensical snapshot
assert out["kpsShares"]>0 and out["debtTotal"]>0 and 1.0<=out["kpsPrice"]<1.5, out
assert all(v is not None for v in out.values()), out
open("kps_surplus.json","w").write(json.dumps(out,indent=1)+"\n")
print(json.dumps(out))
