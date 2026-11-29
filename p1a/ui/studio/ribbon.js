// An original toroidal braid. Surface colour follows its orientation to a fixed studio light.
const surface=document.getElementById('ribbon'),ctx=surface.getContext('2d');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
let tiltX=0,tiltY=0,targetX=0,targetY=0,frame=0,origin=performance.now();
function point(t,u,turn){
 const a=t*2, b=3*t+.4;
 const radius=1.35+.56*Math.cos(b);
 const width=.35*Math.cos(u),thick=.095*Math.sin(u);
 const twist=b+.3;
 const spread=width*Math.cos(twist)-thick*Math.sin(twist);
 const x=(radius+spread)*Math.cos(a),y=(radius+spread)*Math.sin(a),z=.55*Math.sin(b)+width*Math.sin(twist)+thick*Math.cos(twist);
 const c=Math.cos(turn),s=Math.sin(turn),X=x*c-z*s,Z=x*s+z*c;
 const k=.70+tiltY, yy=y*Math.cos(k)-Z*Math.sin(k),zz=y*Math.sin(k)+Z*Math.cos(k);
 return [X*.95+yy*.31,yy*.95-X*.31,zz];
}
function draw(time){
 frame=0;const w=surface.clientWidth,h=surface.clientHeight;if(!w||!h)return;
 const dpi=Math.min(devicePixelRatio,1.5);if(surface.width!==Math.round(w*dpi)||surface.height!==Math.round(h*dpi)){surface.width=Math.round(w*dpi);surface.height=Math.round(h*dpi)}
 ctx.setTransform(dpi,0,0,dpi,0,0);ctx.clearRect(0,0,w,h);
 const progress=reduced.matches?1:Math.min(1,(time-origin)/1350);
 tiltX+=(targetX-tiltX)*.16;tiltY+=(targetY-tiltY)*.16;
 const scale=Math.min(w*.244,h*.251),turn=.28+tiltX-.65*(1-progress)**3;
 const faces=[],N=124,M=12;
 const rings=Array.from({length:N},(_,i)=>Array.from({length:M},(_,j)=>point(i*2*Math.PI/N,j*2*Math.PI/M,turn)));
 for(let i=0;i<N;i++)for(let j=0;j<M;j++){
 const p=rings[i][j],q=rings[(i+1)%N][j],r=rings[i][(j+1)%M],s=rings[(i+1)%N][(j+1)%M];
 const a=q.map((v,k)=>v-p[k]),b=r.map((v,k)=>v-p[k]),n=[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
 const len=Math.hypot(...n)||1, light=Math.abs((-.32*n[0]-.64*n[1]+.7*n[2])/len);
 const gleam=light**7,depth=(p[2]+2)/4;
 const hue=244+83*(.5+.5*Math.sin(i/N*Math.PI*2+.6));
 faces.push({z:(p[2]+s[2])/2,points:[p,q,s,r],color:'hsl('+hue+' '+(40+18*depth)+'% '+(14+20*light+34*gleam+8*depth)+'%)'});
 }
 faces.sort((a,b)=>a.z-b.z);for(const f of faces){ctx.beginPath();f.points.forEach(([x,y],k)=>ctx[k?'lineTo':'moveTo'](w*.5+x*scale,h*.51-y*scale));ctx.closePath();ctx.fillStyle=ctx.strokeStyle=f.color;ctx.lineWidth=.7;ctx.fill();ctx.stroke()}
 if(!reduced.matches&&(progress<1||Math.abs(tiltX-targetX)+Math.abs(tiltY-targetY)>.002))schedule();
}
function schedule(){if(!frame)frame=requestAnimationFrame(draw)}
surface.onpointermove=e=>{if(reduced.matches)return;const b=surface.getBoundingClientRect();targetX=((e.clientX-b.left)/b.width-.5)*.65;targetY=((e.clientY-b.top)/b.height-.5)*.36;schedule()};
surface.onpointerleave=()=>{targetX=targetY=0;schedule()};
new ResizeObserver(schedule).observe(surface);reduced.onchange=()=>{targetX=targetY=tiltX=tiltY=0;schedule()};schedule();
