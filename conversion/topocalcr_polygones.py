# -*- coding: utf-8 -*-
"""Dessin en plan de TopoCalc'R : galeries fermées en polygones.

Repris de `topocalcr2therion.py` 2.0 de Benoît Urruty ; la géométrie est
inchangée, les lignes longues viennent de là. Trois choses diffèrent :
les antennes partent de leur vraie station, leurs azimuts sont tournés de
l'angle propre à chaque séance, et leurs unités sont celles de la séance.

Les parois vont ensemble par couleur de trait (une couleur par étage), se
ferment en polygones que les visées parcourent, et se découpent en scraps de
40 stations au plus. `couches` range les scraps superposés.

Demande shapely 2 (GEOS 3.10 ou plus). Sans lui, `topocalcr_dessin` emploie
la méthode de la version 1.0.
"""
import collections
import math
import re
import struct

import numpy as np
import shapely
from shapely import STRtree
from shapely.geometry import LineString, Point
from shapely.ops import polygonize, unary_union

from .topocalcr_dessin import ECHELLE, bezier, plan, type_therion

if int(shapely.__version__.split(".")[0]) < 2 \
        or shapely.geos_version < (3, 10, 0):
    raise ImportError("shapely 2 et GEOS 3.10 au moins")


def dessiner(cav, c, pre, station, nmax=40, fleches=(), garder=None):
    """Dessin d'une cavité : dict texte, scraps, perdus, couverture, long."""
    if not hasattr(cav, "couleurs"):
        cav.couleurs = couleurs(cav)
    c["COL"] = cav.couleurs
    c, L, G = tout(cav, c)
    c["L"] = L
    S = scraps(cav, c, G, nmax)
    for s in S:
        s["z"] = float(np.median(cav.X[list(s["st"]), 2]))
    R = [(g["reg"]["cov"], sum(q.length for q in g["reg"]["segl"]))
         for g in G if g["reg"]]
    long = sum(n for _, n in R)
    perdus = elements(cav, c, S)
    if garder:          # après coup : les traits sont déjà répartis
        S = [s for s in S if garder(s["st"])]
        long = perdus = 0
    if S and len(fleches):
        tr = STRtree([s["R"] for s in S])
        for ty, q, az in fleches:
            v = [S[i] for i in tr.query(Point(q), predicate="intersects")]
            if v:       # galeries superposées : l'eau coule dans la plus basse
                s = min(v, key=lambda s: s["z"]) if ty == "water-flow" \
                    else v[0]
                s.setdefault("P", []).append((ty, q, az))
    t, S, sans = ecrire_scraps(cav, c, S, pre, station)
    return dict(texte=t, scraps=S, perdus=perdus + sans, long=long,
                couverture=sum(a * n for a, n in R))


def couleurs(cav):
    """Couleur de chaque style de trait. Les copains dessinent chaque étage d'une couleur : c'est ce qui permet
    de savoir quelles parois vont ensemble là où des galeries se superposent."""
    b, o, R = cav.b, 0, []
    for n in cav.styles:
        z = n.encode("cp1252", "replace") + b"\xff\xff\xff\xff"
        i = b.find(z, o)
        if i < 0:
            R.append((0, 0, 0))
            continue
        R.append(tuple(b[i + len(z):i + len(z) + 3]))
        o = i + len(z)
    # deux nuances proches comptent pour une seule couleur
    U = []
    for x in R:
        p = next((u for u in U if sum(abs(p - q) for p, q in zip(u, x)) < 110), None)
        if p is None:
            U.append(x)
    pr = lambda x: min(U, key=lambda u: sum(abs(p - q) for p, q in zip(u, x)))
    return ["n" if max(pr(x)) < 60 else "%02x%02x%02x" % pr(x) for x in R]


def lignes(cav, c, COL):
    L=[]
    for a,s in c['lignes']:
        p=plan(cav,a,c);g=np.r_[True,np.linalg.norm(np.diff(p,axis=0),axis=1)>1e-4];p,r=p[g],a['r'][g]
        if len(p)<2:continue
        nm=cav.styles[s] if s<len(cav.styles) else 'Paroi lissée';f=len(p)>3 and np.linalg.norm(p[0]-p[-1])<.02
        if f:p=p.copy();p[-1]=p[0]
        ty=type_therion(nm);L.append(dict(p=p,r=r,ty=ty,nom=nm,ferme=f,col=COL[s] if s<len(COL) else 'n',mur=ty.startswith('wall')))
    return L

def proche(cav,c,L):
    """Pour chaque point de trait, visées voisines (indice, distance) : l'accroche notée dans le .cav n'est pas toujours la bonne galerie."""
    X=cav.X;c['segs']=[LineString([X[v['f'],:2],X[v['t'],:2]+1e-6]) for v in c['vis']];sg=np.array(c['segs']);tr=STRtree(sg)
    c['lw']=np.array([1.3*max(c['larg'].get(v['f'],2.5),c['larg'].get(v['t'],2.5))+1 for v in c['vis']])
    for l in L:
        pt=shapely.points(l['p']);a,b=tr.query(pt,predicate='dwithin',distance=12)
        d=shapely.distance(pt[a],sg[b]);ok=d<c['lw'][b];l['vs']=(a[ok],b[ok],d[ok]);pp=np.full(len(pt),-1)
        o=np.argsort(-l['vs'][2]);pp[l['vs'][0][o]]=l['vs'][1][o];l['pp']=pp
def groupes(cav,c,L):
    """Visées -> groupes connexes de même couleur, sans superposition, coupés aux grands puits."""
    X=cav.X;vis=c['vis'];m=len(vis);F,T=c['F'],c['T']
    vote=[collections.Counter() for _ in range(m)]
    proche(cav,c,L)
    for l in L:
        w=3 if l['mur'] else 1
        for r in l['r']:vote[r][l['col']]+=w
        for r,n in collections.Counter(l['pp'][l['pp']>=0]).items():vote[r][l['col']]+=w*n
    col=[v.most_common(1)[0][0] if v else None for v in vote]
    adj=collections.defaultdict(list)
    for i in range(m):adj[F[i]].append(i);adj[T[i]].append(i)
    # visées sans dessin : couleur de la voisine la plus proche
    file=collections.deque(i for i in range(m) if col[i])
    while file:
        i=file.popleft()
        for q in(F[i],T[i]):
            for j in adj[q]:
                if col[j] is None:col[j]=col[i];file.append(j)
    d=X[T]-X[F];H=np.hypot(d[:,0],d[:,1]);puits=(np.abs(d[:,2])>10)&(np.abs(d[:,2])>1.7*H)
    # regroupement : même couleur, station commune, pas de croisement en plan avec une visée à un autre niveau
    seg=[LineString([X[a,:2],X[b,:2]]) if H[i]>1e-6 else Point(X[a,:2]) for i,(a,b) in enumerate(zip(F,T))]
    tr=STRtree(seg);cr=collections.defaultdict(set)
    a_,b_=tr.query(seg,predicate='crosses')
    for a,b in zip(a_,b_):
        if a!=b and not {F[a],T[a]}&{F[b],T[b]}:cr[a].add(b)
    g=[-1]*m;k=0
    for s in range(m):
        if g[s]>=0 or puits[s]:continue
        inter=set();file=collections.deque([s]);vu={s}
        while file:
            i=file.popleft()
            if g[i]>=0 or i in inter:continue
            g[i]=k;inter|=cr[i]
            for q in(F[i],T[i]):
                for j in adj[q]:
                    if j not in vu and g[j]<0 and col[j]==col[s] and not puits[j]:vu.add(j);file.append(j)
        k+=1
    # une visée de puits rejoint le groupe du haut
    haut=lambda i:F[i] if d[i,2]<0 else T[i]
    for _ in range(3):
        for i in range(m):
            if g[i]<0:
                N=[g[j] for j in adj[haut(i)] if g[j]>=0] or [g[j] for q in(F[i],T[i]) for j in adj[q] if g[j]>=0]
                if N:g[i]=collections.Counter(N).most_common(1)[0][0]
    for i in range(m):
        if g[i]<0:g[i]=k;k+=1
    return np.array(g),col,puits
def attribuer(L,g,col,LW):
    """Chaque trait va au groupe de sa couleur auquel il se rapporte le plus."""
    gc={}
    for i,q in enumerate(g):gc.setdefault(q,col[i])
    for l in L:
        a,b,d=l['vs'];sc=collections.Counter()
        for q,n in collections.Counter(g[l['r']]).items():sc[q]+=.3*n*(1 if gc[q]==l['col'] else .15)
        # par point : meilleure visée de chaque groupe
        best={}
        for i,j,x in zip(a,b,d):
            q=g[j];w=(1-x/LW[j])*(1 if gc[q]==l['col'] else .15);best[(i,q)]=max(best.get((i,q),0),w)
        for (_i,q),w in best.items():sc[q]+=w
        l['g']=sc.most_common(1)[0][0]
        l['gs']={q for q,n in collections.Counter(q for (i,q),w in best.items() if gc[q]==l['col']).items() if n>1}
def apparier(P,cout,libre):
    """Appariement des bouts de parois : glouton puis échanges deux à deux. cout[i,j], coût d'un bout laissé seul = libre."""
    n=len(P);mate=[-1]*n
    I,J=np.triu_indices(n,1);o=np.argsort(cout[I,J])
    for q in o:
        i,j=I[q],J[q]
        if cout[i,j]>=2*libre:break
        if mate[i]<0 and mate[j]<0:mate[i],mate[j]=j,i
    C=lambda i,j:(libre if i>=0 or j>=0 else 0) if i<0 or j<0 else cout[i,j]
    for _ in range(20):
        ch=False;pr=[(i,mate[i]) for i in range(n) if mate[i]<0 or i<mate[i]]
        for x in range(len(pr)):
            for y in range(x+1,len(pr)):
                a,b=pr[x];c,d=pr[y]
                if b<0 and d<0:
                    if cout[a,c]<2*libre-1e-9:pr[x]=(a,c);pr[y]=(-1,-1);ch=True
                    continue
                if a<0 or c<0:continue
                base=C(a,b)+C(c,d);A=C(a,c)+C(b,d);B=C(a,d)+C(b,c)
                if min(A,B)<base-1e-6:
                    if A<=B:pr[x],pr[y]=(a,c),((b,d) if b>=0 else (d,b))
                    else:pr[x],pr[y]=(a,d) if d>=0 else (a,-1),((b,c) if b>=0 else (c,b))
                    ch=True
        mate=[-1]*n
        for a,b in pr:
            if a>=0 and b>=0:mate[a],mate[b]=b,a
        if not ch:break
    return [(i,mate[i]) for i in range(n) if mate[i]>i]
def largeurs(cav,c):
    """Portée horizontale maximale mesurée autour de chaque station (habillage, sinon gauche/droite)."""
    R={}
    for i,s in cav.st.items():
        l,r=struct.unpack_from('<2d',cav.b,s['deb']+44);w=max([q for q in(l,r) if 0<q<40] or [0])
        if w:R[i]=w
    for v in c['vis']:
        for _,cl,l,_c,i in v['hab']:
            h=l*math.cos(math.radians(cl*v['unites'][1]))
            if h<60:R[i]=max(R.get(i,0),h)
    return R
def cordes(geo,segl,larg,jl,lmax=30):
    """Sections de galerie : pour chaque visée, plus courts segments paroi à paroi passant par elle."""
    if not geo or not segl:return []
    A=np.concatenate([np.array(q.coords)[:-1] for q in geo]);B=np.concatenate([np.array(q.coords)[1:] for q in geo])
    lo,hi=np.minimum(A,B),np.maximum(A,B);R=[]
    for j,s in enumerate(segl):
        a,b=np.array(s.coords[0]),np.array(s.coords[-1]);u=(b-a)/s.length;az=math.atan2(u[1],u[0])
        for f in ((.5,) if s.length<6 else (.2,.5,.8)):
            p=a+f*(b-a);k=np.where((lo<=p+lmax).all(1)&(hi>=p-lmax).all(1))[0]
            if not len(k):continue
            P,D=A[k]-p,B[k]-A[k];best=None
            for th in np.radians(np.arange(35,150,10)):
                d=np.array([math.cos(az+th),math.sin(az+th)])
                den=d[0]*D[:,1]-d[1]*D[:,0]
                with np.errstate(all='ignore'):
                    t_=(P[:,0]*D[:,1]-P[:,1]*D[:,0])/den;w=(P[:,0]*d[1]-P[:,1]*d[0])/den
                ok=(np.abs(den)>1e-12)&(w>=0)&(w<=1);q=t_[ok];pl,mo=q[q>=0],q[q<0]
                if len(pl) and len(mo):
                    x,y=pl.min(),mo.max()
                    if max(x,-y)<larg[j] and x-y<lmax and (best is None or x-y<best[0]):best=(x-y,p+(y-.03)*d,p+(x+.03)*d)
            if best:R.append((jl[j],f,best[0],best[1],best[2]))
    return R
def region(cav,c,L,js,autres=(),dmax=25,colle=.8):
    """Polygone de la galerie d'un groupe : parois + fermetures -> faces parcourues par les visées."""
    X=cav.X;vis=c['vis'];W=[l for l in L if l['mur']]
    if not W and not autres:return None
    W=W+list(autres);ref=set(js);st0={vis[j]['f'] for j in js}|{vis[j]['t'] for j in js}
    for l in W:ref|={r for r,n in collections.Counter(int(r) for r in l['r']).items() if n>1 and l['g']==c['_q'] and (c['_col'][r]==c['_col'][next(iter(js))] or {vis[r]['f'],vis[r]['t']}&st0)}
    js=sorted(ref)
    geo=[LineString(l['p']) for l in W];tr=STRtree(geo)
    bouts=[(k,e,W[k]['p'][0 if e==0 else -1]) for k in range(len(W)) if not W[k]['ferme'] for e in(0,1)]
    add=[];lib=[]
    for k,e,p in bouts:                      # bout posé contre une autre paroi
        pt=Point(p);b=(colle,None)
        for q in tr.query(pt.buffer(colle)):
            if q==k:continue
            dd=geo[q].distance(pt)
            if dd<b[0]:b=(dd,q)
        if b[1] is not None:
            q=geo[b[1]];s=q.project(pt);z=q.interpolate(s)
            # bout contre bout : laissé à l'appariement
            zz=np.array(z.coords[0]);u=zz-p;add.append((p,zz+u/max(1e-6,np.linalg.norm(u))*.03))
        else:lib.append((k,e,p))
    jl=[j for j in js if np.linalg.norm(X[vis[j]['f'],:2]-X[vis[j]['t'],:2])>.05]
    segl=[LineString([X[vis[j]['f'],:2],X[vis[j]['t'],:2]]) for j in jl]
    larg=[1.5*max(c['larg'].get(vis[j]['f'],3),c['larg'].get(vis[j]['t'],3))+2 for j in jl]
    if lib:
        P=np.array([p for _,_,p in lib]);n=len(P);D=np.linalg.norm(P[:,None]-P[None],axis=2)
        I,J=np.triu_indices(n,1);ok=D[I,J]<dmax;I,J=I[ok],J[ok];C=np.full((n,n),1e3)
        if len(I):
            U,V=P[I],P[J];u,v=U+.03*(V-U),V-.03*(V-U);s=shapely.linestrings(np.stack([u,v],1))
            nw=np.bincount(tr.query(s,predicate='intersects')[0],minlength=len(s))
            nl=np.zeros(len(s),int)
            if segl:nl=np.bincount(STRtree(segl).query(s,predicate='intersects')[0],minlength=len(s))
            # les visées du groupe qui passent dans la fermeture : normal en bout de galerie, donc pénalité modérée
            cst=D[I,J]+4*np.minimum(nw,3)+D[I,J]*1.0*np.minimum(nw,2)+2*np.maximum(nl-1,0)
            C[I,J]=C[J,I]=cst
        for i,j in apparier(P,C,dmax*.8):add.append((P[i],P[j]))
    fer=[LineString(s) for s in add if np.linalg.norm(s[0]-s[1])>1e-6]
    cor=cordes(geo,segl,larg,jl);net=shapely.union_all(geo+fer+[LineString(x[3:]) for x in cor],grid_size=.01);faces=[f for f in polygonize(net) if f.area>.02]
    if not faces:return None
    # poids : visées et habillage passant dans chaque face
    S=list(segl);S2=[]
    for j in js:
        v=vis[j];ua,up,rot=v['unites']
        for a,cl,l,_c,i in v['hab']:
            b=X[i,:2];h=l*math.cos(math.radians(cl*up))
            if .3<h<40:th=math.radians(a*ua+rot);S2.append(LineString([b,b+.93*h*np.array([math.sin(th),math.cos(th)])]))
    ft=STRtree(faces);wl=np.zeros(len(faces));wh=np.zeros(len(faces))
    for R,w in((S,wl),(S2,wh)):
        if R:
            a,b=ft.query(R,predicate='intersects')
            for i,k in zip(a,b):w[k]+=faces[k].intersection(R[i]).length
    # station posée dans une face sans visée longue
    bon=[k for k in range(len(faces)) if (wl[k]>.2*min(4,math.sqrt(faces[k].area)) or wh[k]>.5*math.sqrt(faces[k].area)) and faces[k].area<40*(1+wl[k]+wh[k])]
    por=[max(1.,(l_-2)/1.5) for l_ in larg]
    if segl:
        att0=np.zeros(len(faces));a_,b_=ft.query(segl,predicate='intersects')
        for i,k in zip(a_,b_):att0[k]+=faces[k].intersection(segl[i]).length*2*por[i]
        # pilier ou vide entre deux galeries : ni visée ni habillage à la mesure de sa surface
        bon=[k for k in bon if faces[k].area<8 or att0[k]+1.5*wh[k]>.25*faces[k].area]
    if not bon:return None
    # une face bien plus grande que ce que les visées ont mesuré autour d'elles déborde de la galerie
    # (contour ouvert, ou boucle entre deux galeries) : elle est ramenée à la largeur mesurée
    por=[max(1.,(l_-2)/1.5) for l_ in larg]
    att=np.zeros(len(faces))
    if segl:
        a_,b_=ft.query(segl,predicate='intersects')
        qui=collections.defaultdict(list)
        for i,k in zip(a_,b_):
            qui[k].append(i);att[k]+=faces[k].intersection(segl[i]).length*2*por[i]
    for k in bon:
        w=max([por[i] for i in qui.get(k,[])] or [3])
        if faces[k].area>1.15*att[k]+2.5*w*w+2 and qui.get(k):
            z=faces[k].intersection(unary_union([segl[i].buffer(1.15*por[i]+.4) for i in qui[k]]))
            faces[k]=max(polys(z),key=lambda q:q.area) if polys(z) else faces[k]
    R=unary_union([faces[k] for k in bon])
    return dict(cor=cor,cells=[faces[k] for k in bon],R=R,murs=geo,W=W,fer=fer,segl=segl,cov=sum(R.intersection(s).length for s in segl)/max(1e-6,sum(s.length for s in segl)))
def tout(cav,c):
    c['larg']=largeurs(cav,c);L=lignes(cav,c,c['COL']);g,col,pu=groupes(cav,c,L);attribuer(L,g,col,c['lw']);G=[]
    parG=collections.defaultdict(list)
    for i,q in enumerate(g):parG[q].append(i)
    LG=collections.defaultdict(list)
    for l in L:LG[l['g']].append(l)
    sta=collections.defaultdict(set)
    for q,js in parG.items():
        for j in js:sta[c['vis'][j]['f']].add(q);sta[c['vis'][j]['t']].add(q)
    vois=collections.defaultdict(set)
    for v in sta.values():
        for a in v:vois[a]|=v-{a}
    for q,js in parG.items():
        c['_q']=q;c['_col']=col;J=np.zeros(len(g),bool);J[js]=True
        au=[l for l in L if l['mur'] and l['g']!=q and l['col']==col[js[0]] and (J[l['r']].sum()>1 or q in l['gs'])]
        G.append(dict(id=q,js=js,L=LG[q],col=col[js[0]],vois=vois[q],reg=region(cav,c,LG[q],js,au)))
    c['puits']=pu;return c,L,G

def polys(R):
    return [p for p in getattr(R,'geoms',[R]) if p.geom_type=='Polygon' and p.area>.05]
def propre(R):
    R=shapely.set_precision(R,.01);P=polys(R if R.is_valid else R.buffer(0));return unary_union(P) if P else None
def scraps(cav,c,G,nmax=40):
    X=cav.X;vis=c['vis'];S={}
    for g in G:
        if g['reg'] is None:continue
        R=propre(g['reg']['R'])
        if R is None:continue
        st={vis[j]['f'] for j in g['js']}|{vis[j]['t'] for j in g['js']}
        S[g['id']]=dict(id=g['id'],js=list(g['js']),R=R,st=st,col=g['col'],cor=list(g['reg']['cor']),src={g['id']})
    longueur=lambda js,A:sum(A.intersection(c['segs'][j]).length for j in js)
    def adj():
        o=collections.defaultdict(set)
        for q,s in S.items():
            for a in s['st']:o[a].add(q)
        return {tuple(sorted((a,b))) for v in o.values() for a in v for b in v if a<b}
    # 1. zone revendiquée deux fois par des groupes voisins de même couleur : au plus légitime
    for a,b in adj():
        if a not in S or b not in S or S[a]['col']!=S[b]['col']:continue
        I=S[a]['R'].intersection(S[b]['R'])
        if I.area<.05:continue
        x,y=(a,b) if longueur(S[a]['js'],I)<longueur(S[b]['js'],I) else (b,a)
        R=propre(S[x]['R'].difference(I))
        if R is None:del S[x]
        else:S[x]['R']=R
    # 2. fusion des petits groupes, sans superposition ni puits entre eux
    for tour in range(6):
        ch=False
        for a,b in sorted(adj(),key=lambda p:min(len(S[p[0]]['st']),len(S[p[1]]['st'])) if p[0] in S and p[1] in S else 9e9):
            if a not in S or b not in S:continue
            A,B=S[a],S[b];n=len(A['st']|B['st']);m=min(len(A['st']),len(B['st']))
            if n>nmax-4:continue
            meme=A['col']==B['col']
            if not meme and m>10:continue
            I=A['R'].intersection(B['R']).area
            if I>.08*min(A['R'].area,B['R'].area):continue
            if A['R'].distance(B['R'])>1.5:continue
            zA=[X[q,2] for q in A['st']];zB=[X[q,2] for q in B['st']]
            if abs(np.median(zA)-np.median(zB))>(25 if meme else 12):continue
            R=propre(shapely.union_all([A['R'],B['R']],grid_size=.01))
            if R is None:continue
            A['R']=R;A['js']+=B['js'];A['st']|=B['st'];A['cor']+=B['cor'];A['src']|=B['src']
            if len(B['js'])>len(A['js'])-len(B['js']):A['col']=B['col']
            del S[b];ch=True
        if not ch:break
    # 3. découpe à nmax stations, dans les sections étroites
    out=[]
    for s in S.values():
        pile=[s]
        while pile:
            s=pile.pop()
            if len(s['st'])<=nmax-4:out.append(s);continue
            r=couper2(cav,c,s)
            if r is None:s['trop']=1;out.append(s)
            else:pile+=r
    # 4. un seul contour extérieur par scrap
    fin=[]
    for s in out:
        P=sorted(polys(s['R']),key=lambda p:-p.area);sta=list(s['st'])
        if len(P)==1:fin.append(dict(s,R=P[0]));continue
        pt=shapely.points(X[sta,:2]);D=np.array([shapely.distance(p,pt) for p in P]);qui=D.argmin(0);reste=[]
        for i,p in enumerate(P):
            st={q for q,w in zip(sta,qui) if w==i}
            if i and (len(st)<2 or p.area<1.5):reste+=list(st)
            else:fin.append(dict(s,R=p,st=st,js=[j for j in s['js'] if {vis[j]['f'],vis[j]['t']}&st]))
    fin=[s for s in fin if len(s['st'])>=1]
    for s in fin:
        if not s['R'].is_valid:s['R']=max(polys(shapely.make_valid(s['R'])),key=lambda q:q.area)
    # stations voisines ajoutées pour caler les bords, dans la limite de nmax
    for s in fin:
        v=[q for j in s['js'] for q in(vis[j]['f'],vis[j]['t']) if q not in s['st']]
        s['cal']=list(dict.fromkeys(v))
    voisins=collections.defaultdict(list)
    for j,v in enumerate(vis):voisins[v['f']].append(v['t']);voisins[v['t']].append(v['f'])
    for s in fin:
        e=list(dict.fromkeys(q for a in s['st'] for q in voisins[a] if q not in s['st']));e.sort(key=lambda q:s['R'].distance(Point(X[q,:2])))
        s['sts']=list(s['st'])+e[:max(0,nmax-len(s['st']))]
    return fin
def couper2(cav,c,s):
    vis=c['vis'];A=collections.defaultdict(list)
    for j in s['js']:A[vis[j]['f']].append((vis[j]['t'],j));A[vis[j]['t']].append((vis[j]['f'],j))
    cor={}
    for j,f,w,a,b in s['cor']:
        if j not in cor or w<cor[j][0]:cor[j]=(w,a,b)
    # composantes connexes d'abord
    vu={};k=0;ordre=[];par={}
    for r in s['st']:
        if r in vu:continue
        vu[r]=k;par[r]=None;q=[r]
        # parcours en profondeur à partir d'un bout
        loin=r;D={r:0};f=collections.deque([r])
        while f:
            a=f.popleft()
            for b,j in A[a]:
                if b not in D:D[b]=D[a]+1;f.append(b);loin=b
        par[loin]=None;vu[loin]=k;f=[loin]
        while f:
            a=f.pop();ordre.append(a);vu[a]=k
            for b,j in A[a]:
                if b not in par or (b==r and b!=loin and par[b] is None and b not in ordre):par[b]=(a,j);vu[b]=k;f.append(b)
        k+=1
    n=len(s['st']);sz=collections.Counter()
    for a in reversed(ordre):
        sz[a]+=1
        if par[a]:sz[par[a][0]]+=sz[a]
    cand=[]
    for a in ordre:
        if par[a]:
            j=par[a][1];w=cor[j][0] if j in cor else 15;fr=sz[a]/n;x=abs(fr-.5)*2+.05*min(w,20)+(1 if j not in cor else 0)+(3 if min(sz[a],n-sz[a])<4 else 0)
        elif k>1 and 3<sz[a]<n-3:x=abs(sz[a]/n-.5)*2-1
        else:continue
        cand.append((x,a))
    for _,a in sorted(cand,key=lambda q:q[0])[:12]:
        r=essai2(cav,c,s,a,ordre,par,cor)
        if r:return r
    return None
def essai2(cav,c,s,a0,ordre,par,cor):
    vis=c['vis']
    fils=collections.defaultdict(list)
    for a in ordre:
        if par[a]:fils[par[a][0]].append(a)
    B=set();f=[a0]
    while f:a=f.pop();B.add(a);f+=fils[a]
    Asta=s['st']-B
    if not Asta or not B:return None
    tr=[j for j in s['js'] if (vis[j]['f'] in B)!=(vis[j]['t'] in B)]
    ch=[]
    for j in tr:
        if j in cor:
            _,a,b=cor[j];u=(b-a)/max(1e-6,np.linalg.norm(b-a));ch.append(LineString([a-.1*u,b+.1*u]))
    R=s['R'];net=shapely.union_all([p.boundary for p in polys(R)]+ch,grid_size=.01);F=[f for f in polygonize(net) if f.representative_point().within(R)]
    js1=[j for j in s['js'] if vis[j]['f'] in Asta and vis[j]['t'] in Asta];js2=[j for j in s['js'] if vis[j]['f'] in B and vis[j]['t'] in B]
    P=cav.X[:,:2];cote=[]
    for f in F:
        a=sum(f.intersection(c['segs'][j]).length for j in js1)+sum(.5 for q in Asta if f.contains(Point(P[q])));b=sum(f.intersection(c['segs'][j]).length for j in js2)+sum(.5 for q in B if f.contains(Point(P[q])));cote.append(0 if a==b==0 else (1 if a>b else -1))
    for _ in range(20):
        if all(cote):break
        for i,f in enumerate(F):
            if not cote[i]:
                v=[(f.boundary.intersection(g.boundary).length,cote[k]) for k,g in enumerate(F) if k!=i and cote[k] and f.distance(g)<.02]
                if v:cote[i]=max(v)[1]
        else:
            if not any(cote):return None
    r=[]
    for z,st,js in((1,Asta,js1),(-1,B,js2)):
        Q=[f for f,q in zip(F,cote) if q==z]
        RR=propre(unary_union(Q)) if Q else None
        if RR is None:continue      # rien de dessiné de ce côté
        r.append(dict(s,js=js,st=set(st),R=RR,cor=[x for x in s['cor'] if x[0] in set(js)],bord=s.get('bord',set())|{q for j in tr for q in(vis[j]['f'],vis[j]['t'])}))
    return r if len(r)==2 or (r and len(r[0]['st'])<len(s['st'])*.9) else None


def commun(a, b):
    """Longueur de a dans b ; GEOS refuse parfois la grille de calcul."""
    for option in (dict(grid_size=.01), {}):
        try:
            return a.intersection(b, **option).length
        except shapely.errors.GEOSException:
            pass
    return 0.0


def elements(cav, c, S):
    """Répartit les traits et les textes dans les scraps. Ajoute à chaque scrap s['E'] : (type, options, points, fermé, lissé)."""
    L = c["L"]
    murs = [l for l in L if l["mur"]]
    geo = [LineString(l["p"]) for l in murs]
    tr = STRtree(geo) if geo else None
    pres = np.array(["presumed" in l["ty"] for l in murs])
    zone = STRtree([s["R"] for s in S]) if S else None

    def segments(ring):
        """Contour -> suites (type de paroi, points) : paroi dessinée, présumée, ou raccord invisible."""
        P = np.array(ring.coords)
        M = shapely.points((P[1:] + P[:-1]) / 2)
        k = np.zeros(len(M), int)
        if tr is not None:
            a, b = tr.query(M, predicate="dwithin", distance=.025)
            for i, j in zip(a, b):
                k[i] = 1 if not pres[j] or k[i] == 1 else 2
        d = np.linalg.norm(P[1:] - P[:-1], axis=1)
        n = len(k)                                   # petits raccords absorbés par la paroi voisine
        for i in range(n):
            if k[i] == 0 and d[i] < .15 and (k[i - 1] or k[(i + 1) % n]):
                k[i] = k[i - 1] or k[(i + 1) % n]
        if (k == k[0]).all():
            return [(int(k[0]), P, True)]
        r0 = next(i for i in range(n) if k[i] != k[i - 1])
        o, i = [], 0
        while i < n:
            j = i
            while j < n and k[(r0 + j) % n] == k[(r0 + i) % n]:
                j += 1
            o.append((int(k[(r0 + i) % n]), np.array([P[(r0 + q) % n] for q in range(i, j + 1)]), False))
            i = j
        return o
    TY = {0: "wall -subtype invisible", 1: "wall", 2: "wall -subtype presumed"}
    for s in S:
        s["E"], s["T"] = [], []
        R = shapely.geometry.polygon.orient(s["R"], 1)      # contour parcouru avec le vide à gauche
        for z, ring in enumerate([R.exterior, *R.interiors]):
            for ty, P, ferme in segments(ring):
                q = np.array(LineString(P).simplify(.02).coords) if not ferme else np.array(shapely.simplify(ring, .02).coords)
                s["E"].append([TY[ty], " -outline in" if z else "", q, ferme, ty > 0])
    # parois qui ne bordent aucun contour : tracées sans participer au contour
    bords = [s["R"].boundary.buffer(.04) for s in S]
    tb = STRtree(bords) if bords else None

    def scrap_de(g, l):
        if zone is None:
            return None
        n = collections.Counter()
        for i in zone.query(g, predicate="dwithin", distance=3):
            n[i] = commun(g, S[i]["R"].buffer(.3)) + .01 + (3 if l["g"] in S[i]["src"] else 0) + (1 if S[i]["col"] == l["col"] else 0)
        return S[n.most_common(1)[0][0]] if n else None
    perdus = 0
    for l, g in zip(murs, geo):
        if tb is not None:
            v = [bords[i] for i in tb.query(g, predicate="intersects")]
            for b in v:
                g = g.difference(b)
        for p in getattr(g, "geoms", [g]):
            if p.length > .4:
                s = scrap_de(p, l)
                if s is None:
                    perdus += 1
                else:
                    s["E"].append([l["ty"], " -outline none", np.array(p.coords), False, True])
    for l in L:
        if not l["mur"]:
            s = scrap_de(LineString(l["p"]), l)
            if s is None:
                perdus += 1
            else:
                s["E"].append([l["ty"], "", l["p"], l["ferme"], l["ty"] != "rock-border"])
    for a, t in c["textes"]:
        if t and S:
            p = Point(plan(cav, a, c)[0])
            j = int(a["r"][0])
            v = {c["vis"][j]["f"], c["vis"][j]["t"]}
            s = min(S, key=lambda s: s["R"].distance(p) - (5 if v & s["st"] else 0))
            s["T"].append((np.array(p.coords[0]), t))
    return perdus


def ecrire_scraps(cav, c, S, pre, station):
    """Texte du .th2 d'une cavité."""
    X = cav.X
    org = np.round(X[c["T"], :2].mean(0))
    f = lambda v: "%.2f" % (v * ECHELLE)
    o = ["encoding  utf-8", "# %s : dessin en plan converti de TopoCalc'R (%s)" % (c["nom"], cav.nom), ""]
    sans, ne = 0, 0
    for s in sorted(S, key=lambda s: -s["z"]):
        noms = [(station(q), X[q, :2] - org) for q in s["sts"]]
        noms = [(n, p) for n, p in noms if n]
        if len(noms) < 2:
            s["nom"] = None
            sans += len(s["E"])
            continue
        ne += 1
        s["nom"] = nm = "%s-%d" % (pre, ne)
        o += ["scrap %s -projection plan -scale [0 0 %g 0 0 0 10 0 m]" % (nm, 10 * ECHELLE), ""]
        for n, (x, y) in noms:
            o.append('  point %s %s station -name "%s"' % (f(x), f(y), n))
        o.append("")
        for k, (ty, op, q, ferme, lisse) in enumerate(s["E"]):
            q = q - org
            eau = ty == "water"
            if eau:
                ty, op = "border -subtype invisible", " -id eau-%s-%d" % (nm, k)
            o.append("  line %s%s%s" % (ty, " -close on" if ferme else "", op))
            for p, cp in (bezier(q, ferme) if lisse and len(q) > 2 else [(p, None) for p in q]):
                o.append("    " + " ".join(f(v) for w in ((cp[0], cp[1], p) if cp else (p,)) for v in w))
            o.append("  endline")
            if eau:
                o += ["  area water", "    eau-%s-%d" % (nm, k), "  endarea"]
        for p, t in s["T"]:
            x, y = p - org
            t = re.sub(r"\s*[\r\n]+\s*", "<br>", t.replace('"', "'"))
            ech = "xs" if re.fullmatch(r"[-+]?\s*\d+([.,]\d+)?\s*m?\.?", t) else "s" if len(t) < 7 else "m"
            o.append('  point %s %s label -scale %s -text "%s"' % (f(x), f(y), ech, t))
        for ty, p, az in s.get("P", []):
            x, y = p - org
            o.append("  point %s %s %s%s" % (f(x), f(y), ty, " -orientation %.1f" % (round(az, 1) % 360) if az is not None else ""))
        o += ["endscrap", ""]
    return "\n".join(o), [s for s in S if s["nom"]], sans


def couches(S):
    """Couches de la carte, de haut en bas : deux scraps superposés ne sont jamais dans la même couche."""
    S = sorted(S, key=lambda s: -s["z"])
    g = [s["R"] for s in S]
    tr, niv = STRtree(g), {}
    for i, s in enumerate(S):
        n = 0
        for j in tr.query(g[i], predicate="intersects"):
            if j < i and g[i].intersection(g[j]).area > .3:
                n = max(n, niv[j] + 1)
        niv[i] = n
    r = collections.defaultdict(list)
    for i, n in niv.items():
        r[n].append(S[i])
    return [r[n] for n in sorted(r)]


def symboles_svg(chemin, cav):
    """Flèches d'eau, d'air et d'entrée d'un export SVG de TopoCalc'R (Plani). Le SVG est en mètres."""
    t = open(chemin, encoding="utf8", errors="replace").read()
    P = collections.defaultdict(list)
    for m in re.finditer(r'<tspan x="([-\d.]+)" y="([-\d.]+)">([^<]+)</tspan>', t):
        P[m[3]].append((float(m[1]), float(m[2])))
    D = [(cav.X[i, 0] - P[s["nom"]][0][0], cav.X[i, 1] + P[s["nom"]][0][1]) for i, s in cav.st.items() if len(P.get(s["nom"], ())) == 1]
    if len(D) < 5:
        return None
    dx, dy = np.median(np.array(D), axis=0)
    noms = {m[1]: m[2].strip().lower() for m in re.finditer(r'<symbol id="([^"]*)">\s*<desc>([^<]*)', t)}
    R = []
    for m in re.finditer(r'<use xlink:href="#([^"]*)"\s*transform="translate\(([-\d.]+),([-\d.]+)\)[^"]*rotate\(([-\d.]+)\)', t):
        n = noms.get(m[1], "")
        ty = "water-flow" if "eau" in n or n.split()[-1:] == ["courant"] else "air-draught" if "air" in n else None
        if ty:
            R.append((ty, np.array([float(m[2]) + dx, dy - float(m[3])]), (90 + float(m[4])) % 360))
    return R
