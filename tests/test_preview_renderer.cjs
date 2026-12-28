// Exercise the read-only viewer's JS with a minimal DOM/canvas harness, without a browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const template = fs.readFileSync(path.join(__dirname, '..', 'base_preview.html'), 'utf8');
const script = template.match(/<script>([\s\S]*?)<\/script>/)[1];
const ids = [...template.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
const ctx = new Proxy({}, {get(o,k){return o[k] || (()=>{});}});
const elements = new Map(ids.map(id=>[id,{
  id, style:{}, checked:false, value:'', dataset:{}, options:[], disabled:false, textContent:'',
  clientWidth:850, clientHeight:600, selectedIndex:0, getContext:()=>ctx,
  replaceChildren(){this.options=[];this.value='';},
  append(el){this.options.push(el);if(this.options.length===1)this.value=el.value;},
  addEventListener(name,handler){this[name]=handler;},setPointerCapture(){},getBoundingClientRect(){return {left:35,top:70}}
}]));
const $=id=>elements.get(id);
$('display').value='points'; $('renderer').value='canvas'; $('groundY').value='0'; $('depth').value='5';$('opacity').value='16';$('showGround').checked=true;
let frames=[];
const data={label:'Synthetic test',total:4,coverage:1,skipped:0,models:{F_FLOOR:{vertices:[[0,0,0],[2,0,0],[0,2,0]],indices:[0,1,2]}},
 objects:[
   {index:0,ObjectID:'^BASE_FLAG',Position:[0,0,0],Up:[0,1,0],At:[0,0,1]},
   {index:1,ObjectID:'^F_FLOOR',Position:[4,2,0],Up:[0,2,0],At:[0,0,2]},
   {index:2,ObjectID:'^U_POWERLINE',Position:[2,1,0],Up:[0,1,0],At:[3,0,0]},
   {index:3,ObjectID:'^U_SWITCHPROX',Position:[3,-1,0],Up:[0,1,0],At:[0,0,1]}
 ]};
const messages=[];
const context=vm.createContext({document:{getElementById:$,createElement:()=>({})},window:{devicePixelRatio:1},performance,console:{info:msg=>messages.push(msg)},
  ResizeObserver:class{constructor(cb){this.cb=cb}observe(){this.cb()}},requestAnimationFrame:cb=>frames.push(cb)});
const flush=()=>{while(frames.length)frames.shift()()};
vm.runInContext(script.replace('/*PREVIEW_DATA*/null',JSON.stringify(data)),context);flush();
assert.match($('status').textContent,/4 visible \/ 4/);
assert.equal($('shapes').disabled,false);
assert.equal($('rememberDisplay').checked,false);
assert.equal($('display').value,'points');
$('display').value='shapes';$('display').onchange();flush();
assert.deepEqual(messages,[]);
assert.match($('status').textContent,/1 rendered with meshes/);
$('rememberDisplay').checked=true;$('rememberDisplay').onchange();
assert.equal(messages.pop(),'NMS_DISPLAY:shapes');
$('display').value='points';$('display').onchange();flush();
assert.equal(messages.pop(),'NMS_DISPLAY:points');
vm.runInContext("applyDisplayPreference({remember_viewer_display:true,viewer_display_mode:'shapes'})",context);flush();
assert.equal($('display').value,'shapes');
assert.equal(messages.length,0);
$('shapes').disabled=true;
vm.runInContext("applyDisplayPreference({remember_viewer_display:true,viewer_display_mode:'shapes'})",context);flush();
assert.equal($('display').value,'points');
assert.equal($('rememberDisplay').checked,true);
assert.equal(messages.length,0); // fallback must not overwrite remembered Shapes
$('shapes').disabled=false;
vm.runInContext("applyDisplayPreference({remember_viewer_display:true,viewer_display_mode:'shapes'})",context);flush();
assert.equal($('display').value,'shapes');
$('rememberDisplay').checked=false;$('rememberDisplay').onchange();
assert.equal(messages.pop(),'NMS_DISPLAY:off');
assert.equal($('display').value,'shapes'); // current base stays as-is
$('hideElectrical').checked=true;$('hideElectrical').oninput();flush();
assert.match($('status').textContent,/3 visible/);
$('hideLogic').checked=true;$('hideLogic').oninput();flush();
assert.match($('status').textContent,/2 visible/);
$('query').value='#1';$('query').oninput();flush();
assert.equal($('matches').options.length,1);
$('focus').onclick();flush();
assert.match($('part').textContent,/#1 \^F_FLOOR/);
$('groundPart').onclick();flush();assert.equal(Number($('groundY').value),2);
$('top').onclick();flush();$('front').onclick();flush();$('side').onclick();flush();$('orbit').onclick();flush();
assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(DATA)',context)),data);
// A projected point under the cursor stays anchored, even after panning,
// with an offset canvas, in either display mode, and at both zoom limits.
for(const mode of ['points','shapes']){
 $('display').value=mode;$('display').onchange();flush();
 vm.runInContext('camera.pan=[37,-29]',context);
 const point=()=>Array.from(vm.runInContext('project(DATA.objects[1].Position)',context));
 for(const deltaY of [-200,200,-1e9,1e9]){
  const before=point();
  $('view').wheel({clientX:before[0]+35,clientY:before[1]+70,deltaY,preventDefault(){}});
  const after=point();
  assert.ok(Math.abs(before[0]-after[0])<1e-6 && Math.abs(before[1]-after[1])<1e-6);
  flush();
 }
}
$('fit').onclick();flush();
console.log('Renderer JS: points, shapes, filters, focus, ground, cameras, immutable input passed.');
// Exercise renderer selection and fallback with an injected WebGL adapter stub.
vm.runInContext(`class PreviewGPU {
  constructor(){this.renderer='Test Hardware';this.software=false}
  render(){return {shaped:new Set([1]),calls:1,triangles:1,instances:1,geometries:1}}
}`,context);
$('display').value='shapes';$('renderer').value='auto';$('renderer').onchange();flush();
assert.match($('diagnostics').textContent,/WebGL 2.*Test Hardware/);
assert.equal($('gpuView').style.visibility,'visible');
vm.runInContext('gpu.software=true',context);$('renderer').onchange();flush();
assert.match($('diagnostics').textContent,/Canvas 2D.*Software WebGL detected/);
assert.equal($('gpuView').style.visibility,'hidden');
$('renderer').value='gpu';$('renderer').onchange();flush();
assert.match($('diagnostics').textContent,/WebGL 2 \(software\)/);
vm.runInContext("gpu.render=()=>{throw Error('simulated context failure')}",context);$('quality').onchange();flush();
assert.match($('diagnostics').textContent,/Canvas 2D.*Fallback: simulated context failure/);
assert.equal($('gpuView').style.visibility,'hidden');
console.log('Renderer selection: GPU, software detection, explicit WebGL, failure fallback passed.');
// Benchmark uses requestAnimationFrame and restores the initial yaw.
let clock=0;context.performance={now:()=>{clock+=25;return clock}};
const yaw=vm.runInContext('camera.yaw',context);
$('benchmark').onclick();flush();
assert.match($('benchmarkResult').textContent,/Canvas 2D: .* FPS, .* ms avg CPU\/frame/);
assert.equal(vm.runInContext('camera.yaw',context),yaw);
$('benchmark').onclick();$('benchmark').onclick();flush();
assert.equal($('benchmarkResult').textContent,' Canceled');
console.log('Benchmark: result, camera restoration and cancellation passed.');
