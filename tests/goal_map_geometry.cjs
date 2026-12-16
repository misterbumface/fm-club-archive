// Run with node tests/goal_map_geometry.cjs. Test the actual inline renderer helper.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const source = fs.readFileSync(__dirname + '/../app/templates/public/_goal_maps.js', 'utf8');
const route = Function(source.slice(source.indexOf('function shotRoute'), source.indexOf('function select('))
  + '; return shotRoute;')();
for (const sign of [-1, 1]) {
  const start = [75.52, sign * 10.74], end = [92.28, sign * 3.54];
  const result = route(start, end, 90);
  assert.deepEqual(result.end, end);
  const t = (90-start[0])/(end[0]-start[0]);
  const at = u => (1-u)**2*start[1] + 2*u*(1-u)*result.control + u*u*end[1];
  assert.ok(Math.abs(at(t)) < 3.44);
  for (let i=0; i<=100; i++) assert.ok(Math.abs(at(t+(1-t)*i/100)) < 3.66);
}
assert.deepEqual(route([80, 2], [91, 1], 90), {end:[91, 1]});

// Revilla's corner to Barberini, River Plate v Atlanta, 90+4.
const carryPose = Function(source.slice(source.indexOf('function carryPose'), source.indexOf('function select('))
  + '; return carryPose;')();
const steps = [
  {a:[100.35,31.44], b:[83.66,8.75]},
  {a:[83.66,8.75], b:[95.69,16.89], number:9},
  {a:[95.69,16.89], b:[91.01,23.24]}
];
for (const f of [0,.5,1,.25,0]) {
  const {x,y,s,ball} = carryPose(steps,1,f,x=>10*x,y=>-10*y,15);
  assert.equal(s.number,9);
  assert.ok(Math.abs(x-(83.66+12.03*f)*10)<1e-6);
  assert.ok(Math.abs(y+(8.75+8.14*f)*10)<1e-6);
  assert.ok(Math.hypot(ball[0]-x,ball[1]-y)>15);
}

// A receiver starts on the pitch, meets the pass, then takes over the carry.
const {receivePath,receiverAt}=Function(source.slice(source.indexOf('function receivePath'),source.indexOf('function select('))
  + ';return {receivePath,receiverAt}')();
const pass={kind:'pass',a:[57.32,.28],b:[73.29,31.58]};
const path=[[62.322,21.509],[67.784,25.537],pass.b];
assert.equal(receivePath(pass,{},path),path);
for(const i of [0,1,2,1,0])assert.deepEqual(receiverAt(path,i/2,true),path[i]);
assert.equal(receivePath({...pass,kind:'shot'},{}),null);
const short={...pass,a:[70,30]};
assert.deepEqual(receiverAt(receivePath(short,{}),.5,false),short.b);
const lead=receivePath(pass,{});
assert(receiverAt(lead,.5,false)[0]<pass.b[0]);
assert.deepEqual(receiverAt(lead,1,false),pass.b);

// QPR, 35' Đurđević. The short carry previously played nearly seven
// tracking ticks in half a second, then stalled during the return pass.
const {scheduleMove,shirtPath,shirtAt}=Function(source.slice(source.indexOf('function scheduleMove'),source.indexOf('function select('))
  + ';return {scheduleMove,shirtPath,shirtAt}')();
const move=[
  ['throw',19,8383,[102.48,34.57]],['carry',10,8384.56465,[101.08,28.47]],
  ['pass',10,8391.5,[102.21,28.04]],['cross',19,8392,[96.84,32.13]],
  ['shot',17,8399.3,[99.28,-6.66]]
].map(([kind,number,clock,a])=>({kind,number,clock,a,start:0,end:1250}));
move.forEach((s,i)=>s.b=move[i+1]?.a);
assert.equal(scheduleMove(move),move.at(-1).start+1250);
for(const [i,s] of move.slice(0,-1).entries()){
  assert.equal(s.end,move[i+1].start);
  assert.ok(Math.abs((s.end-s.start)/250-(move[i+1].clock-s.clock))<1e-8);
}
const runner=shirtPath({number:10,attacking:true,positions:[[101,28],null,[101.68,28.45],[101.84,28.43],[102.01,28.29],[102.21,28.04],[102.21,28.04],[102.21,28.04],[101.97,27.69]]},8383,move);
for(const s of [move[2],move[1],move[2]]){
  assert.deepEqual(shirtAt(runner,s.clock),s.a);
  for(const dt of [-.01,.01]){
    const [x,y]=shirtAt(runner,s.clock+dt);
    assert.ok(Math.hypot(x-s.a[0],y-s.a[1])<.03);
  }
}

// Rodríguez controls the ball four times before passing in Godoy's build-up.
const beatsFor=Function(source.slice(source.indexOf('function carryBeats'),source.indexOf('function receivePath'))
  + ';return carryBeats')();
const carry={number:12,clock:21708,start:0,end:2000,a:[0,0],b:[1.13,-.27]};
carry.beats=beatsFor(carry,{clock:21716},[[12,21708],[9,21709],[12,21710],[12,21712],[12,21714]]);
assert.deepEqual(carry.beats,[0,.25,.5,.75,1]);
const offset=f=>{
  const {ball,x,y}=carryPose([carry],0,f,x=>x*6,y=>y*6,12);
  return [ball[0]-x,ball[1]-y];
};
for(const t of [0,.25,.5,.75]){
  const peak=Math.hypot(...offset(t+1/12));
  assert(peak>Math.hypot(...offset(t))+.35);
  assert(peak<Math.hypot(...offset(t+.25))+.65);
}
const axis=offset(0),len=Math.hypot(...axis);
for(let i=0;i<=200;i++){
  const [x,y]=offset(i/200);
  assert(Math.abs(x*axis[1]-y*axis[0])/len<.15);
  assert(Math.hypot(x,y)<12*1.2);
}
// An incoming ball and a return pass must not rotate the control point.
const back=[{a:[-6,0],b:carry.a},carry,{a:carry.b,b:[-6,0]}];
for(const f of [0,.02,.5,.98,1]){
  const {ball,x,y}=carryPose(back,1,f,x=>6*x,y=>6*y,12);
  assert.deepEqual([ball[0]-x,ball[1]-y],offset(f));
}
assert.deepEqual(beatsFor({...carry,end:120},null,[]),[0,1]);
assert(beatsFor({...carry,b:[10,0]},null,[]).length>2);
