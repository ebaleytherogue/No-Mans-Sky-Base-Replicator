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
  addEventListener(){},setPointerCapture(){},getBoundingClientRect(){return {left:0,top:0}}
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
const context=vm.createContext({document:{getElementById:$,createElement:()=>({})},window:{devicePixelRatio:1},performance,
  ResizeObserver:class{constructor(cb){this.cb=cb}observe(){this.cb()}},requestAnimationFrame:cb=>frames.push(cb)});
const flush=()=>{while(frames.length)frames.shift()()};
vm.runInContext(script.replace('/*PREVIEW_DATA*/null',JSON.stringify(data)),context);flush();
assert.match($('status').textContent,/4 visible \/ 4/);
assert.equal($('shapes').disabled,false);
$('display').value='shapes';$('display').onchange();flush();
assert.match($('status').textContent,/1 rendered with meshes/);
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
