// Shared by the tactical canvas and the standalone 3D bundle.
// Coordinates are metres, times in seconds. All impact clocks stay fixed.
module.exports=(()=>{
const startTime=-18, gravity=9.81, radius=.123;
const mix=(x,y,f)=>x+(y-x)*f, clamp=f=>Math.max(0,Math.min(1,f));
// A rebound can reverse on a sample well outside the scorer's reach.
// Keep the clock and height, correcting only the rendered horizontal vertex.
function reboundTurn(clip,contact,fixture){
 if(!fixture||contact!==clip.shotClock||clip.shotPath||clip.repairFlight||
    clip.jumpers.length||clip.redirects?.length||!clip.contact)return null;
 const i=(contact-startTime)*4;
 if(!Number.isInteger(i)||i<1||i>=clip.frames.length-1)return null;
 const row=clip.frames[i],[x,y]=row[clip.scorer],[bx,by]=row[22];
 const dx=bx-x,dy=by-y,d=Math.hypot(dx,dy);
 if(d<1.25||d>2.5||Math.hypot(x-clip.contact[0],y-clip.contact[1])>.35||
    !(clip.ballZ?.[i]>0&&clip.ballZ[i]<1.5))return null;
 const a=clip.frames[i-1][22],b=clip.frames[i+1][22];
 const dot=([u,v])=>(u-bx)*dx+(v-by)*dy;
 if(dot(a)<d||dot(b)<.3*d||(a[0]-bx)*(b[0]-bx)+(a[1]-by)*(b[1]-by)<=0)return null;
 const point=[x+.84*dx/d,y+.84*dy/d];
 if([a,b].some(q=>Math.hypot(q[0]-point[0],q[1]-point[1])>9))return null;
 return {i,point};
}
function splitRelease(c){
 // A recorded kick can mark the beginning of a swing. Only override
 // an unreachable instant if both flights meet beside the scorer.
 if(!c.shotPath && (c.shotClock==null || c.shotClock===7.25)){
  const [a,b,d,e]=c.frames.slice(100,104).map(row=>row[22]);
  const dist=(x,y)=>Math.hypot(x[0]-y[0],x[1]-y[1]);
  if(dist(b,c.frames[101][c.scorer])>1.45){
   const vin=b.map((x,k)=>x-a[k]),vout=e.map((x,k)=>x-d[k]);
   const dv=vin.map((x,k)=>x-vout[k]);
   const f=dv.reduce((sum,v,k)=>sum+v*(d[k]-vout[k]-b[k]),0)/(dv[0]**2+dv[1]**2);
   const inbound=b.map((x,k)=>x+f*vin[k]),outbound=d.map((x,k)=>x-(1-f)*vout[k]);
   const point=inbound.map((x,k)=>(x+outbound[k])/2);
   const player=c.frames[101][c.scorer].map((x,k)=>mix(x,c.frames[102][c.scorer][k],f));
   if(f>.08&&f<.95&&Math.hypot(...dv)>2&&dist(inbound,outbound)<.35&&dist(point,player)<1.2)
    return {time:7.25+.25*f,point,resolved:true};
  }
 }
 // A header event may mark the start of the jump. Use the intersection
 // of the inbound cross and outbound shot when both samples agree.
 if(c.shotPath&&(!c.jumpers.length||c.shotClock==null))return;
 if(c.shotClock!=null){
  const f=(c.shotClock-7.25)*4;
  if(!(f>0&&f<1))return;
  const [a,b,d,e]=c.frames.slice(100,104).map(row=>row[22]);
  const incoming=b.map((x,i)=>x+(x-a[i])*f);
  const outgoing=d.map((x,i)=>x+(x-e[i])*(1-f));
  const gap=Math.hypot(...incoming.map((x,i)=>x-outgoing[i]));
  if(gap>.55)return;
  const point=incoming.map((x,i)=>mix(x,outgoing[i],f));
  if(c.jumpers.length){
   const player=c.frames[101][c.scorer].map((x,i)=>mix(x,c.frames[102][c.scorer][i],f));
   if(Math.hypot(...point.map((x,i)=>x-player[i]))>.52)return;
  }
  return {time:c.shotClock,point};
 }
 if(c.jumpers.length||c.height>.15)return;
 const [a,b,d,e]=c.frames.slice(100,104).map(row=>row[22]);
 const sub=(p,q)=>p.map((x,i)=>x-q[i]),dot=(x,y)=>x[0]*y[0]+x[1]*y[1];
 const vin=sub(b,a),vout=sub(e,d),delta=sub(vout,vin);
 if(Math.hypot(...vout)<Math.max(4,1.8*Math.hypot(...vin)))return;
 const f=dot(sub(vout,sub(d,b)),delta)/dot(delta,delta);
 if(!(f>.1&&f<.98))return;
 const point=b.map((x,k)=>x+vin[k]*f);
 const error=point.map((x,k)=>x+vout[k]*(1-f)-d[k]);
 const player=c.frames[101][c.scorer].map((x,k)=>mix(x,c.frames[102][c.scorer][k],f));
 if(Math.hypot(...error)>.22||Math.hypot(...sub(point,player))>.95)return;
 return {time:7.25+.25*f,point};
}

function release(clip,fixture){
 let runningStrike=fixture?splitRelease(clip):null,contact;
 // Refine airborne contacts between samples using the event location.
 contact=clip.shotTime;
 if(fixture){
  const near=clip.frames[101][22],next=clip.frames[102][22];
  const dx=next[0]-near[0],dy=next[1]-near[1];
  const fraction=clamp(((clip.contact[0]-near[0])*dx+(clip.contact[1]-near[1])*dy)/(dx*dx+dy*dy||1));
  contact=7.25+(fraction>.1?Math.min(.92,fraction)*.25:0);
  // A fast turn (especially a first-time shot) can be a sample later.
  const gap=i=>Math.hypot(...clip.frames[i][22].map((v,k)=>v-clip.frames[i][clip.scorer][k]));
  if(gap(102)<gap(101)&&gap(102)<1.5)contact=7.5;
  else if(gap(101)<.95)contact=7.25;
  if(clip.shotPath)contact=clip.shotPath.keys[0][0];
  if(runningStrike)contact=runningStrike.time;
  // Tie the foot or head cue and the trajectory to one verified release.
  // A geometric estimate must not override a measured contact clock.
  if(!runningStrike?.resolved&&Number.isFinite(clip.shotClock)&&clip.shotClock>=7.25&&clip.shotClock<7.5){
   contact=clip.shotClock;
   if(runningStrike&&Math.abs(runningStrike.time-contact)>.025)runningStrike=null;
  }
 }
 const strikeTurn=reboundTurn(clip,contact,fixture);
 let point=strikeTurn?.point??runningStrike?.point??clip.contact;
 if(Number.isInteger((contact-startTime)*4)){
  point=strikeTurn?.point??clip.frames[(contact-startTime)*4][22];
 }else if(clip.shotPath&&!clip.jumpers.length&&clip.height<.3){
  point=clip.frames[101][22].map((v,k)=>v+(v-clip.frames[100][22][k])*(contact-7.25)*4);
 }
 return {contact,runningStrike,strikeTurn,point};
}
// Fixed endpoints and independent velocities either side of an impulse.
// Ground friction and air drag change speed within free-flight intervals.
// Estimate sideways curvature only from consistent changes of heading.
function loft(a,b,dt,span){
 return Math.max(0,mix(a,b,clamp(dt/span))+gravity*.5*dt*(span-dt));
}
function flight(rows,line){
 if(rows.length<2||rows[0][0]!==0||rows[0][1]>=line)return null;
 const segments=[];
 let length=0,cross=null;
 for(let i=1;i<rows.length;i++){
  const p=rows[i-1],q=rows[i],dt=q[0]-p[0],dx=q[1]-p[1],dy=q[2]-p[2];
  const d=Math.hypot(dx,dy),v=d/dt;
  if(!(dt>0&&Number.isFinite(v)))return null;
  const last=segments.at(-1),ratio=last?v/last.v:0;
  const ground=p[3]<=.16&&q[3]<=.16;
  const finish=p[1]<line&&q[1]>=line;
  // Do not smooth through a post, save, bounce or a line crossing.
  const free=!finish&&cross===null&&dt>=.075&&d>.08;
  const decel=ground?2.2:.012*v*v;
  const drag=free?Math.min(.075,.5*decel*dt/Math.max(.1,v)):0;
  let bend=0;
  if(free&&last&&last.dt>.08&&ratio>.72&&ratio<1.08&&last.d>.1){
   const angle=Math.atan2(last.dx*dy-last.dy*dx,last.dx*dx+last.dy*dy);
   if(Math.abs(angle)<.21)bend=angle*dt/(dt+last.dt);
  }
  segments.push({p,q,dt,dx,dy,d,v,drag,bend});
  if(cross===null){
   const portion=finish?(line-p[1])/dx:1;
   length+=d*portion;
   if(finish)cross=p[0]+portion*dt;
  }
 }
 if(!cross)return null;
 const speed=3.6*length/cross;
 // Reject broken or near-zero windows rather than displaying wild numbers.
 const kmh=cross>=.06&&speed>=1&&speed<=180?Math.round(speed):null;
 return {rows,segments,seconds:rows.at(-1)[0],cross,kmh};
}
function position(plan,t){
 const s=plan.segments.find(r=>t<=r.q[0])||plan.segments.at(-1);
 const f=clamp((t-s.p[0])/s.dt),w=f*(1-f);
 const u=f+s.drag*w,b=s.bend*w;
 return [s.p[1]+u*s.dx+b*s.dy,s.p[2]+u*s.dy-b*s.dx];
}
function fromClip(c,strike){
 const {point,contact}=strike;
 if(!point||!Number.isFinite(contact))return null;
 const rows=[[0,...point,c.height]];
 for(let i=Math.floor((contact-startTime)*4)+1;i<c.frames.length;i++){
  const p=c.frames[i][22];
  rows.push([startTime+i/4-contact,...p,c.ballZ?.[i]??c.arc?.[i]]);
  if(p[0]>=105)break;
 }
 return flight(rows,105);
}
function label(plan){return plan?.kmh?'Est. avg. '+plan.kmh+' km/h':''}
function untrackedSeconds(metres){
 // Illustrative tempo only. No speed badge without timed observations.
 const v=14+10*(1-Math.exp(-metres/12));
 return Math.max(.12,metres/v);
}
// The tactical page only needs the scorer and ball around the strike.
function tactical(data,legacy,line){
 if(data){
  const c={...data,scorer:0,frames:new Array(100),ballZ:new Array(100)};
  for(const [ball,player,z] of data.samples){
   const row=[player];row[22]=ball;c.frames.push(row);c.ballZ.push(z);
  }
  const plan=fromClip(c,release(c,true));
  if(plan)return line===105?plan:flight(plan.rows.map(([t,x,y,z])=>[t,x+(line-105),y,z]),line);
 }
 if(legacy?.seconds>0&&legacy.path?.length)
  return flight(legacy.path.map(([f,x,y])=>[f*legacy.seconds,x,y]),line);
 return null;
}
return {tactical,release,loft,flight,position,fromClip,label,untrackedSeconds,radius,gravity};
})();
