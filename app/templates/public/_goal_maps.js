(() => {
  const physics = (() => {
    const module = {};
    {% include 'public/_ball_physics.js' %}
    return module.exports;
  })();
  const goals = {{ maps|tojson }};
  const runs = {{ (reel.runs if reel and reel.runs is defined else {})|tojson }};
  const box = document.getElementById('goal-maps');
  const get = selector => box.querySelector(selector);
  const canvas = get('canvas'), ctx = canvas.getContext('2d');
  if (!ctx) return;
  const tabs = [...box.querySelectorAll('[data-goal]')];
  const play = get('.gm-play'), all = get('.gm-all'), seek = get('input'), speed = get('.gm-speed');
  const verbs = {switch:'Switch', pass:'Pass', throw:'Throw-in', cross:'Cross', corner:'Corner',
                 attempt:'Shot',parry:'Parry',clearance:'Clearance', carry:'Carry', shot:'Shot'};
  let index, goal, squad, steps, total, time, last, frame, running = false, series = false, rate = 1;
  box.hidden = false;
  // Only for confirmed goals. The two event points do not measure spin or flight.
  // Solve the quadratic at the goal line. After subdivision, its remaining
  // control point and both ends must all be inside the net (convex hull).
  function shotRoute(a, b, length) {
    const clamp = (v, limit) => Math.max(-limit, Math.min(limit, v));
    const end = [length + Math.max(.12, Math.min(2.48, b[0]-length)), clamp(b[1],3.62)];
    const t = (length-a[0])/(end[0]-a[0]);
    const straight = a[1]+(end[1]-a[1])*t;
    if (!(t>0 && t<1) || Math.abs(straight)<=3.44) return {end};
    // Give the drawn ball room around the post on small screens. Limit
    // extra bend for endpoints just centimetres beyond the line.
    const entry = clamp(straight,3.44-Math.min(.31,3*t*(1-t)));
    const control = (a[1]+end[1])/2+(entry-straight)/(2*t*(1-t));
    if (Math.abs((1-t)*control+t*end[1])<=3.62 && Math.abs(control)<25)
      return {end, control};
    // Extreme close-range angles use two arcs with a shared tangent at the line.
    return {end, entry, t};
  }
  // All positions depend on the playhead so scrubbing and replay agree.
  function carryPose(steps, k, f, X, Y, radius) {
    const s=steps[k],dx=X(s.b[0])-X(s.a[0]),dy=Y(s.b[1])-Y(s.a[1]);
    const x=X(s.a[0])+dx*f,y=Y(s.a[1])+dy*f;
    // Keep a steady contact point. The pass comes to the foot, so the
    // ball never has to orbit the disc when the player changes direction.
    const length=Math.hypot(dx,dy);
    const ux=length?dx/length:0,uy=length?dy/length:1;
    const beats=s.beats||[0,1];
    let j=0;
    while(j<beats.length-2&&beats[j+1]<=f)j++;
    const span=beats[j+1]-beats[j],u=(f-beats[j])/span;
    const stride=length*span;
    // Quick push, slower catch-up. Keep the excursion proportional to
    // the ground covered, particularly when controlling almost in place.
    const pulse=6.75*u*(1-u)**2;
    const reach=radius*1.12+Math.min(radius*.34,stride*.30)*pulse;
    const side=(j%2?-1:1)*Math.min(radius*.045,stride*.06)*pulse;
    return {x,y,s,ball:[x+reach*ux-side*uy,y+reach*uy+side*ux]};
  }
  function carryBeats(step,next,touches){
    const duration=step.end-step.start;
    const beats=[0];
    const span=next?.clock-step.clock;
    if(span>0)for(const [number,clock] of touches){
      const f=(clock-step.clock)/span;
      if(number===step.number&&(f-beats.at(-1))*duration>=260&&(1-f)*duration>=260)beats.push(f);
    }
    beats.push(1);
    // For untracked stretches, estimate a running cadence. Avoid repeated
    // taps on a stationary ball or during a quick one-touch exchange.
    if(beats.length===2){
      const metres=Math.hypot(step.b[0]-step.a[0],step.b[1]-step.a[1]);
      const count=Math.max(1,Math.min(Math.round(duration/530),Math.ceil(metres/1.8)));
      return Array.from({length:count+1},(_,i)=>i/count);
    }
    return beats;
  }
  function receivePath(s, next, tracked) {
    if (!next || s.kind==='carry' || s.kind==='shot') return null;
    if (tracked) return tracked;
    // Without tracking, illustrate only clear forward balls. Keep short
    // exchanges and set pieces at the recorded reception point.
    const gain=s.b[0]-s.a[0];
    const lead=s.kind==='pass' || s.kind==='switch' ? Math.min(9,Math.max(0,gain-11)*.46) : 0;
    if(lead<1.5)return [s.b,s.b];
    const lateral=Math.sign(s.b[1])*Math.min(Math.abs(s.b[1]),lead*.55);
    return [[s.b[0]-lead,s.b[1]-lateral],s.b];
  }
  function receiverAt(path,f,tracked){
    const t=Math.max(0,Math.min(1,f));
    const u=(tracked?t:t*(.36+.64*t))*(path.length-1);
    const j=Math.min(path.length-2,Math.floor(u));
    return path[j].map((v,i)=>v+(path[j+1][i]-v)*(u-j));
  }
  // One tracking tick lasts 250 ms. Keep that rate across the whole build-up,
  // even when a short touch is followed by a long run off the ball.
  function scheduleMove(steps){
    for(let i=steps.length-2;i>=0;i--){
      const s=steps[i], next=steps[i+1];
      const metres=Math.hypot(s.b[0]-s.a[0],s.b[1]-s.a[1]);
      // Rounded event times can leave too little time for the ball to travel.
      const ticks=Math.max(1,4*metres/(s.kind==='carry'?10:30));
      s.clock=Math.min(s.clock,next.clock-ticks);
    }
    const shot=steps.at(-1), finish=shot.end-shot.start;
    for(const s of steps)s.start=(s.clock-steps[0].clock)*250;
    for(let i=0;i<steps.length-1;i++)steps[i].end=steps[i+1].start;
    return shot.end=shot.start+finish;
  }
  function wears(actor,s){
    return s && s.kind!=='parry' && actor.attacking!==(s.kind==='clearance') &&
      actor.number!=null && actor.number===s.number;
  }
  // Merge contact points once, independent of which shirt has the label.
  // Leave room to approach and leave each touch without snapping back to
  // an inconsistent adjacent sample. Bridge missing samples in the same path.
  function shirtPath(actor,first,steps){
    const contacts=actor.keeper?[]:steps.filter(s=>wears(actor,s)).map(s=>[s.clock,s.a]);
    const path=contacts.slice();
    actor.positions.forEach((point,i)=>{
      if(!point)return;
      const t=first+i;
      if(contacts.some(([at,p])=>Math.abs(t-at)<Math.max(.75,Math.hypot(point[0]-p[0],point[1]-p[1])/2.5)))return;
      path.push([t,point]);
    });
    return path.sort((a,b)=>a[0]-b[0]);
  }
  function shirtAt(path,t){
    if(!path.length)return null;
    if(t<=path[0][0])return path[0][1];
    let j=1;
    while(j<path.length && path[j][0]<t)j++;
    if(j===path.length)return path[j-1][1];
    const [a,p]=path[j-1], [b,q]=path[j], u=(t-a)/(b-a);
    // Monotone cubic interpolation rounds turns without overshooting stops.
    return p.map((v,k)=>{
      const d=(q[k]-v)/(b-a);
      const slope=(i,l)=>{
        if(!path[i]||!path[l])return d;
        const r=(path[l][1][k]-path[i][1][k])/(path[l][0]-path[i][0]);
        return r*d>0?2*r*d/(r+d):0;
      };
      return v+(q[k]-v)*u+(b-a)*u*(1-u)*((1-u)*(slope(j-2,j-1)-d)+u*(d-slope(j,j+1)));
    });
  }
  function select(i) {
    index = i;
    const entry = goals[i];
    goal = entry.goal_map;
    squad = runs[i]?.squad || goal.defence;
    total = 0;
    const prefix=runs[i]?.prefix||[];
    const move=prefix.concat(goal.steps);
    const plan=physics.tactical(runs[i]?.shot,goal.flight,goal.length);
    steps = move.map((s,k) => {
      const start = total, distance = Math.hypot(s.b[0]-s.a[0],s.b[1]-s.a[1]);
      total += s.kind==='carry' ? Math.min(2400,450+distance*88) : 670+distance*28;
      const shot=s.kind==='shot';
      const flight=shot && (plan ? {...goal.flight,plan,seconds:plan.seconds,
        path:plan.rows.map(([t,x,y])=>[t/plan.seconds,x,y])} : goal.flight);
      if(shot||s.kind==='attempt')
        total=start+1000*(flight?.seconds||physics.untrackedSeconds(distance));
      const route = s.kind==='shot' && !flight ? shotRoute(s.a,s.b,goal.length) : null;
      const tracked=goal.rebound_note ? null : runs[i]?.[k-prefix.length];
      const receive=receivePath(s,move[k+1],tracked);
      if(tracked&&!shot&&s.kind!=='attempt')total=Math.max(total,start+Math.min(3200,(tracked.length-1)*250));
      return {...s, receive, tracked, flight, b:flight ? flight.path.at(-1).slice(1) : route ? route.end : s.b, route, start, end:total};
    });
    const scorer = steps.at(-1);
    if(squad){
      // Anchor the shot to the strike frame. Estimate only missing action times.
      const last=squad.strike??(squad.first+squad.players[0].positions.length-13);
      scorer.clock ??= last+1;
      for(let j=steps.length-2;j>=0;j--){
        const step=steps[j], next=steps[j+1];
        if(!Number.isFinite(step.clock)||step.clock>next.clock)
          step.clock=next.clock-(step.end-step.start)*.004;
      }
      total=scheduleMove(steps);
      for(const actor of squad.players)actor.path=shirtPath(actor,squad.first,steps);
    }
    for(const [j,s] of steps.entries())if(s.kind==='carry')
      s.beats=carryBeats(s,steps[j+1],runs[i]?.touches||[]);
    tabs.forEach((tab,k)=>tab.setAttribute('aria-pressed',String(i===k)));
    get('.gm-score').textContent = entry.minute + '   ·   ' + entry.score.join('–') + '   ·   ' + (entry.side === 0 ? {{ g.home.name|tojson }} : {{ g.away.name|tojson }});
    get('h3').textContent = scorer.name;
    get('.gm-copy p').textContent = [goal.story || entry.text,goal.keeper_note].filter(Boolean).join(' ');
    get('.gm-key').textContent = 'Solid lines show passes. Dashes show carries. Control touches are reconstructed. Gold shows the shot. ' +
      (squad ? 'Blue attacks. Red defends. Orange marks the defending keeper. Positions outside the tracking window are approximate.' +
        (goal.flight ? ' Keeper touches are inferred.' : '') : goal.flight ? 'Orange marks the goalkeeper. Any keeper touch is inferred.' :
      'Runs use tracking where available. Other movement, shot curves and timing are approximate.');
    get('.gm-stats').textContent = [goal.distance != null ? goal.distance.toFixed(1)+' m from goal' : '',
      goal.xg != null ? goal.xg.toFixed(2)+' xG' : '', physics.label(plan)].filter(Boolean).join('   ·   ');
    time = total;
    draw();
  }
  function sample(rows,t){
    if(t<=rows[0][0])return rows[0].slice(1);
    for(let i=1;i<rows.length;i++){
      const a=rows[i-1], b=rows[i];
      if(t<=b[0]){
        const f=(t-a[0])/(b[0]-a[0]);
        return [a[1]+(b[1]-a[1])*f,a[2]+(b[2]-a[2])*f];
      }
    }
    return rows.at(-1).slice(1);
  }
  function draw() {
    const w=canvas.clientWidth, h=canvas.clientHeight, dpr=Math.min(devicePixelRatio||1,3);
    if (!w || !h) return;
    if (canvas.width!==Math.round(w*dpr) || canvas.height!==Math.round(h*dpr)) {
      canvas.width=Math.round(w*dpr); canvas.height=Math.round(h*dpr);
    }
    ctx.setTransform(dpr,0,0,dpr,0,0);
    const L=goal.length, W=goal.width, points=steps.flatMap(s=>[s.a,s.b,...(s.receive||[])]);
    const radius=squad?Math.min(12,Math.max(6,w/67)):Math.min(15,Math.max(9,w/46));
    if(squad)points.push([-4,W/2],[-4,-W/2]);
    const top=Math.max(9,...points.map(p=>p[1])), bottom=Math.min(-9,...points.map(p=>p[1]));
    const scale=Math.min((w-3*radius)/(L+4-Math.min(L-30,...points.map(p=>p[0]))),
                         (h-3*radius)/(top-bottom));
    const spare=Math.max(0,w-3*radius-(L+4-Math.min(...points.map(p=>p[0])))*scale);
    const X=x=>squad?w/2+(x-L/2)*scale:w-1.6*radius-Math.min(w*.14,spare*.24)-(L+4-x)*scale, Y=y=>h/2+((top+bottom)/2-y)*scale;
    const line=(x,y,u,v)=>{ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.stroke();};
    const dot=(x,y,r,fill,border)=>{
      ctx.beginPath(); ctx.arc(x,y,r,0,Math.PI*2);
      if(fill){ctx.fillStyle=fill;ctx.fill();}
      if(border){ctx.strokeStyle=border;ctx.stroke();}
    };
    ctx.fillStyle='#10543f';ctx.fillRect(0,0,w,h);
    for(let i=0;i<12;i++){
      ctx.fillStyle=i%2?'#126549':'#146d50';
      ctx.fillRect(X(i*L/12),Y(W/2),L*scale/12+0.5,W*scale);
    }
    ctx.lineWidth=1.35;ctx.strokeStyle='#b8e4ceaa';
    ctx.strokeRect(X(0),Y(W/2),L*scale,W*scale);
    line(X(L/2),Y(W/2),X(L/2),Y(-W/2));
    dot(X(L/2),Y(0),9.15*scale,null,ctx.strokeStyle);
    dot(X(L/2),Y(0),2,ctx.strokeStyle);
    for(const dir of [1,-1]){
      const x=dir===1?L:0;
      for(const [depth,width] of [[16.5,40.32],[5.5,18.32]]) {
        ctx.strokeRect(X(x),Y(width/2),-dir*depth*scale,width*scale);
      }
      dot(X(x-dir*11),Y(0),2,ctx.strokeStyle);
      ctx.beginPath(); const angle=dir===1?Math.PI:0;
      ctx.arc(X(x-dir*11),Y(0),9.15*scale,angle-.926,angle+.926);ctx.stroke();
    }
    ctx.fillStyle='#d5fff13d';ctx.fillRect(X(L),Y(3.66),2.6*scale,7.32*scale);
    ctx.lineWidth=.65;ctx.strokeStyle='#dcfff854';
    for(let i=1;i<6;i++)line(X(L+i*2.6/6),Y(3.66),X(L+i*2.6/6),Y(-3.66));
    for(let i=1;i<16;i++)line(X(L),Y(3.66-i*7.32/16),X(L+2.6),Y(3.66-i*7.32/16));
    ctx.lineWidth=1.35;ctx.strokeStyle='#e2f5ee';ctx.strokeRect(X(L),Y(3.66),2.6*scale,7.32*scale);
    ctx.lineWidth=3;line(X(L),Y(3.66),X(L),Y(-3.66));
    const current=steps.findIndex(s=>time<s.end);
    const k=current<0?steps.length-1:current, active=steps[k];
    const markers=[];
    let ball;
    for(const s of steps.slice(0,k+1)){
      const f=Math.min(1,Math.max(0,(time-s.start)/(s.end-s.start)));
      const x=X(s.a[0]),y=Y(s.a[1]),dx=X(s.b[0])-x,dy=Y(s.b[1])-y;
      let u=x+dx*f;
      let v=y+dy*f, angle=Math.atan2(dy,dx);
      const color=s.kind==='attempt'?'#ffde72':s.kind==='parry'?'#ff983c':s.kind==='shot'?'#ffda37':s.kind==='clearance'?'#ffad94':'#fff';
      ctx.strokeStyle=color;ctx.lineWidth=s.kind==='shot'?3.5:2;
      if(s.kind==='carry')ctx.setLineDash([4,4]);
      if(s.flight){
        const path=s.flight.path;
        const [along,left]=s.flight.plan?physics.position(s.flight.plan,f*s.flight.seconds):sample(path,f);
        u=X(along);v=Y(left);
        ctx.beginPath();ctx.moveTo(x,y);
        for(const [t,a,b] of path)if(t>0 && t<f)ctx.lineTo(X(a),Y(b));
        ctx.lineTo(u,v);ctx.stroke();
        const prev=path.at(-2);
        angle=Math.atan2(v-Y(prev[2]),u-X(prev[1]));
      } else if (s.route?.control != null || s.route?.entry != null) {
        // Draw the same partial curve the ball follows, including when seeking.
        ctx.beginPath();ctx.moveTo(x,y);
        const arc=(ax,ay,bx,by,cy,p)=>{
          const cx=(ax+bx)/2, mx=ax+(cx-ax)*p, my=ay+(cy-ay)*p;
          v=ay*(1-p)**2+2*cy*p*(1-p)+by*p*p;
          ctx.quadraticCurveTo(mx,my,ax+(bx-ax)*p,v);
          angle=Math.atan2(by-cy,bx-cx);
        };
        if (s.route.control != null) arc(x,y,x+dx,y+dy,Y(s.route.control),f);
        else {
          const {entry,t}=s.route;
          arc(x,y,X(L),Y(entry),Y(entry),Math.min(1,f/t));
          if(f>t) arc(X(L),Y(entry),x+dx,y+dy,Y(entry),(f-t)/(1-t));
        }
        ctx.stroke();
      } else line(x,y,u,v);
      ball=[u,v];
      ctx.setLineDash([]);
      if(s.kind!=='carry'){
        const len=Math.hypot(dx,dy), inset=s.kind==='shot'?0:radius+3;
        if(f===1 && len>inset+radius+7){
          ctx.save();ctx.translate(u,v);ctx.rotate(angle);ctx.fillStyle=color;
          ctx.beginPath();ctx.moveTo(-inset,0);ctx.lineTo(-inset-8,-4);ctx.lineTo(-inset-8,4);ctx.fill();ctx.restore();
        }
        markers.push({x,y,s});
      }
    }
    const next=steps[k+1];
    const labels=[];
    if (active.kind==='carry') {
      const pose=carryPose(steps,k,(time-active.start)/(active.end-active.start),X,Y,radius);
      markers.push(pose);
      labels.push(pose);
      ball=pose.ball;
    } else if (current>=0 && active.kind!=='parry' && active.kind!=='attempt') {
      const passer=markers.at(-1);
      labels.push(passer);
      const f=(time-active.start)/(active.end-active.start);
      const previous=steps[k-1];
      // A one-touch reception and the following release share one point.
      const foot=s=>{
        const x=X(s.a[0]),y=Y(s.a[1]),dx=X(s.b[0])-x,dy=Y(s.b[1])-y;
        const inset=Math.min(.32,radius*1.12/(Math.hypot(dx,dy)||1));
        return [x+dx*inset,y+dy*inset];
      };
      const from=previous?.kind==='carry'?carryPose(steps,k-1,1,X,Y,radius).ball:
        previous?.receive?foot(active):null;
      if(active.receive){
        const [x,y]=receiverAt(active.receive,f,active.tracked);
        const receiver={x:X(x),y:Y(y),s:next};
        markers.push(receiver);
        labels.push(receiver);
        // Use fixed endpoints throughout the pass, even when the receiver
        // runs onto it. Capping the inset keeps short passes going forward.
        const start=from||foot(active);
        const end=next.kind==='carry'?carryPose(steps,k+1,0,X,Y,radius).ball:foot(next);
        ball=start.map((v,i)=>v+(end[i]-v)*f);
      }else if(from){
        // Join the existing shot trajectory without changing the finish.
        const origin=active.flight?.path[0];
        const ox=origin?X(origin[1]):passer.x,oy=origin?Y(origin[2]):passer.y;
        const distance=Math.hypot(ball[0]-ox,ball[1]-oy);
        const blend=Math.max(0,1-distance/(radius*2.5))*(1-f);
        ball[0]+=(from[0]-ox)*blend;
        ball[1]+=(from[1]-oy)*blend;
      }
    }
    if(active.kind==='attempt')labels.push(markers.at(-1));
    if(active.kind==='parry'){
      const receiver={x:X(next.a[0]),y:Y(next.a[1]),s:next};
      markers.push(receiver);labels.push(receiver);
    }
    // A parry is a change in flight, not a second attacking player.
    for(let i=markers.length-1;i>=0;i--)if(markers[i].s.kind==='parry')markers.splice(i,1);
    let touched=false;
    const shot=steps.at(-1), flight=shot.flight;
    const f=(time-shot.start)/(shot.end-shot.start);
    if(squad){
      const progress=Math.max(0,Math.min(1,(time-active.start)/(active.end-active.start)));
      const clock=active.clock+progress*(next?next.clock-active.clock:(shot.end-shot.start)*.004);
      // The move is still drawn in full. Earlier shirt markers are replaced by
      // their current positions so a pass-and-return never duplicates a player.
      const involved=labels.slice();
      if(current<0)involved.push(markers.at(-1));
      markers.length=labels.length=0;
      for(const actor of squad.players){
        const point=shirtAt(actor.path,clock);
        if(!point)continue;
        const x=X(point[0]),y=Y(point[1]);
        const focus=involved.find(m=>wears(actor,m.s));
        if(actor.keeper){
          const keeper={x,y,s:{kind:'keeper',name:flight?.name||'Goalkeeper',number:actor.number}};
          markers.push(keeper);
          if(f>=-1||active.kind==='attempt'||active.kind==='parry')labels.push(keeper);
          continue;
        }
        if(focus){
          if(active.kind==='carry' && focus.s===active){
            ball=[x+ball[0]-focus.x,y+ball[1]-focus.y];
          }
          focus.x=x;
          focus.y=y;
          markers.push(focus);
          if(current>=0)labels.push(focus);
          continue;
        }
        const marker={x,y,s:{kind:actor.attacking?'support':'defender',number:actor.number,name:actor.name}};
        markers.unshift(marker);
        if(actor.contact&&actor.name&&f>=-.25&&f<=.65)labels.push(marker);
      }
    }else if(flight?.keeper){
      const [a,b]=sample(flight.keeper,f);
      const keeper={x:X(a),y:Y(b),s:{kind:'keeper',name:flight.name,number:flight.number}};
      markers.push(keeper);
      if(f>=-1||active.kind==='attempt'||active.kind==='parry')labels.push(keeper);
    }
    if(flight){
      if(flight.touch!=null && f>=flight.touch){
        touched=true;
        const [along,left]=sample(flight.path,flight.touch);
        ctx.lineWidth=2;
        dot(X(along),Y(left),radius*.64,'#ff912a66','#ffba66');
      }
    }
    // Shrink overlapping discs instead of pushing players off their paths.
    if(squad)for(const m of markers){
      let nearest=Infinity;
      for(const other of markers)if(m!==other)
        nearest=Math.min(nearest,Math.hypot(m.x-other.x,m.y-other.y));
      m.radius=Math.min(radius,Math.max(radius*.74,nearest*.5));
    }
    // Keep repeated touches on the same spot from obscuring a shirt number.
    const drawn=[];
    for(const marker of squad?markers:markers.reverse()){
      const {x,y,s}=marker;
      if(!squad&&!labels.includes(marker)){
        if(drawn.some(m=>Math.hypot(x-m.x,y-m.y)<radius*1.6))continue;
        if(s.number!=null && drawn.some(m=>m.s.number===s.number && m.s.name===s.name))continue;
      }
      drawn.push({x,y,s});
      ctx.lineWidth=2;
      const size=marker.radius??radius;
      dot(x,y,size,s.kind==='keeper'?'#bd5009':s.kind==='clearance'||s.kind==='defender'?'#b72e42':'#143eaf',s.kind==='shot'?'#ffda37':'white');
      ctx.fillStyle='white';ctx.font='bold '+Math.round(size*1.06)+'px Arial';ctx.textAlign='center';ctx.textBaseline='middle';
      ctx.fillText(s.number??'•',x,y+0.5);
    }
    ctx.lineWidth=1.6;
    // Place names beside their shirts. Prefer a stable position above,
    // with room for the second name, the ball and other player markers.
    const placed=[];
    for(const {x,y,s} of labels){
      ctx.font='bold '+Math.max(12,radius)+'px Arial';
      const size=Math.min(w-4,ctx.measureText(s.name).width+16);
      const r=radius+16;
      // Pick the side away from the flight for the whole pass, so a moving
      // ball cannot drag the passer's label from one side to the other.
      const receiving=s!==active;
      const away=receiving ? active.a : active.b;
      const side=X(away[0])<x?1:-1;
      const vertical=Y(away[1])<y?1:-1;
      const above=[x,y+vertical*r], beside=[x+side*(size/2+radius+5),y];
      const nearEdge=receiving && active.receive?.some(p=>Y(p[1])<r+13||Y(p[1])>h-r-13);
      const choices=[...(nearEdge?[beside,above]:[above,beside]),[x,y-vertical*r],[x-side*(size/2+radius+5),y],
                     [x,y-r-26],[x,y+r+26]];
      let best,score=Infinity;
      for(const [cx,cy] of choices){
        const left=Math.max(2,Math.min(w-size-2,cx-size/2));
        if(cy<13||cy>h-13)continue;
        const hits=(px,py,margin)=>px>left-margin&&px<left+size+margin&&Math.abs(py-cy)<12+margin;
        const cost=placed.some(b=>Math.abs(cy-b.y)<26&&left<b.right+3&&left+size>b.x-3)?100:0;
        const penalty=cost+drawn.filter(m=>hits(m.x,m.y,radius)).length*5+(hits(...ball,radius*.48)?8:0);
        if(penalty<score){score=penalty;best={x:left,y:cy,right:left+size};}
        if(!score)break;
      }
      if(!best)continue;
      placed.push(best);
      ctx.fillStyle='#0b181bf0';ctx.fillRect(best.x,best.y-12,size,24);
      ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='white';
      ctx.fillText(s.name,best.x+size/2,best.y+1,size-12);
    }
    if(current<0){
      ctx.lineWidth=1.6;
      dot(...ball,radius,'#ffd23055','#ffda37');
    }
    dot(...ball,radius*.44,'white','#12282b');
    let caption=current<0?'GOAL!  '+active.name+(touched?' · Possible touch by '+flight.name:''):
      touched?'Possible touch · '+flight.name:
      active.kind==='parry'?'Parried by '+flight.name+' · '+next.name+' follows up':
      active.kind==='attempt'?'Shot · '+active.name:
      (active.challenge?'Challenge':verbs[active.kind])+'  ·  '+active.name+(next && next.name!==active.name?' → '+next.name:'');
    if(active.kind==='shot'&&flight?.plan?.kmh)caption+=' · '+physics.label(flight.plan);
    if(get('.gm-caption').textContent!==caption)get('.gm-caption').textContent=caption;
    seek.value=Math.round(1000*time/total);
    seek.setAttribute('aria-valuetext',caption);
  }
  function stop(){
    cancelAnimationFrame(frame); running=series=false;
    play.textContent=time>=total?'↻ Replay':'▶ Play';all.textContent='Play all';
  }
  function advance(now){
    time+=(now-last)*rate; last=now;
    if(time>=total+(series?1700:0)){
      if(series && index+1<goals.length){select(index+1);time=0;}
      else {time=total;draw();stop();return;}
    }
    draw();frame=requestAnimationFrame(advance);
  }
  function start(multi=false){
    stop();running=true;series=multi;
    if(time>=total)time=0;
    last=performance.now();play.textContent='Ⅱ Pause';all.textContent=multi?'Stop all':'Play all';
    draw();frame=requestAnimationFrame(advance);
  }
  {% if reel %}{% include 'public/_match_switch.js' %}{% endif %}
  function watch(i){
    stop(); select(i);
    {% if reel %}if(frame3d){sendGoal(true);return;}{% endif %}
    start();
  }
  tabs.forEach((tab,i)=>tab.onclick=()=>watch(i));
  // The feed is parsed after the player. Delegate clicks, including keyboard
  // activation of the link, to the existing commentary container.
  box.closest('#commentary').addEventListener('click', event => {
    const card = event.target.closest('.event-goal');
    const link = card?.querySelector('a[data-watch]');
    if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (!event.target.closest('a') && !window.getSelection().isCollapsed) return;
    const i = tabs.findIndex(tab => tab.dataset.goal === link.dataset.watch);
    if (i < 0) return;
    event.preventDefault();
    watch(i);
    box.scrollIntoView({block:'start', behavior:'instant'});
    (play.offsetWidth ? play : tabs[i]).focus({preventScroll:true});
  });
  play.onclick=()=>running?stop():start();
  all.onclick=()=>{if(series)stop();else{select(0);start(true);}};
  speed.onclick=()=>{rate=rate===1?2:rate===2 ? 0.5 : 1;speed.textContent=rate+'×';};
  seek.oninput=()=>{time=total*Number(seek.value)/1000;stop();draw();};
  document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});
  select(0);new ResizeObserver(draw).observe(canvas);
})();
