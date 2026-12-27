// Exercise the shipped pairing UI in Node without a Bluetooth adapter or browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(__dirname+'/../static/index.html','utf8');
const radio = html.slice(html.indexOf('let radioState,'),html.indexOf('</script>'));
const elements = {};
const listeners = {};
class Element {
  children = [];
  open = false;
  opens = 0;
  setAttribute(key,value){ this[key]=value; }
  removeAttribute(key){ delete this[key]; }
  scrollIntoView(){ this.scrolled=true; }
  append(...nodes){
    for(const node of nodes){
      if(node.parent)node.parent.children=node.parent.children.filter(c=>c!==node);
      node.parent=this;
      this.children.push(node);
    }
  }
  get lastElementChild(){ return this.children.at(-1); }
  replaceChildren(){ this.children=[]; }
  showModal(){ assert(!this.open); this.open=true; this.opens++; }
  close(){ this.open=false; }
}
const $ = id => elements[id] ??= new Element();
const document = {
  createElement:()=>new Element(),
  addEventListener:(event,fn)=>{ listeners[event]=fn; }
};
const saved = {name:'S300',address:'speaker',role:'speaker',paired:true,connected:false};
const nearby = {name:'New speaker',address:'new',paired:false};
const state = {ready:true,mode:null,speakers:[saved,nearby],phones:[],name:'S300-equaliser'};
const actions=[];
let offline=false;
async function api(path,body){
  assert.equal(path,'bluetooth');
  if(offline)throw new Error('Offline');
  if(body){
    actions.push(JSON.parse(JSON.stringify(body)));
    if(['reject','approve'].includes(body.action))state.prompt=null;
  }
  return state;
}
const context=vm.createContext({$,document,api,restarting:false,clearTimeout(){},setTimeout(){}});
const tick=()=>new Promise(resolve=>setImmediate(resolve));
async function run(){
  vm.runInContext(radio,context);
  await tick();
  const found=$('found'),dialog=$('confirm');
  assert.equal(found.children.length,1);
  await found.children[0].children[1].onclick();
  assert.deepEqual(actions.pop(),{action:'connect',address:'speaker'});
  state.mode='scan';
  await context.radioPoll();
  assert.equal(found.children.length,2);
  await found.children[1].children[1].onclick();
  assert.deepEqual(actions.pop(),{action:'connect',address:'new'});
  state.speaker=saved;
  state.mode=null;
  await context.radioPoll();
  assert.equal($('speakerReconnect').hidden,false);
  await $('speakerReconnect').onclick();
  assert.deepEqual(actions.pop(),{action:'connect',address:'speaker'});

  state.phone={name:'Old phone',address:'old'};
  state.paired=[saved,{name:'My phone',address:'11:22',role:'phone',paired:true}];
  await context.radioPoll();
  const paired=$('pairedList');
  assert.equal(paired.children.length,2);
  const actionsFor=i=>paired.children[i].lastElementChild.children;
  assert.equal(actionsFor(0)[0].textContent,'Reconnect');
  assert.equal(actionsFor(1)[0].textContent,'Use');
  await actionsFor(0)[0].onclick();
  assert.deepEqual(actions.pop(),{action:'reconnect',address:'speaker'});
  await actionsFor(1)[0].onclick();
  assert.deepEqual(actions.pop(),{action:'reconnect',address:'11:22'});
  actionsFor(1)[1].onclick();
  assert.equal($('forgetName').textContent,'My phone');
  assert.equal($('forgetAddress').textContent,'11:22');
  assert($('forgetDialog').open);
  $('forgetCancel').onclick();
  assert(!$('forgetDialog').open);
  assert.equal(actions.length,0);
  actionsFor(1)[1].onclick();
  await $('forgetConfirm').onclick();
  assert.deepEqual(actions.pop(),{action:'forget',address:'11:22',confirm:true});
  state.paired=[saved];
  await context.radioPoll();
  assert.equal(paired.children.length,1);
  actionsFor(0)[1].onclick();
  state.mode='phone';
  await context.radioPoll();
  assert.equal(actionsFor(0)[0].disabled,false);
  assert(actionsFor(0)[1].disabled);
  state.prompt={name:'Phone',id:'one',address:'11:22',code:null,already_paired:true};
  listeners.visibilitychange();
  await tick();
  assert(!$('forgetDialog').open);
  assert(actionsFor(0)[0].disabled);
  assert(actionsFor(0)[1].disabled);
  assert.equal($('phone').textContent,'Phone');
  assert.match($('question').textContent,/pairing is complete/);
  assert(dialog.open);
  assert($('code').hidden);
  assert.equal($('pairName').textContent,'Phone');
  assert.equal($('pairAddress').textContent,'11:22');
  state.prompt.name='Renamed';
  await context.radioPoll();
  assert.equal($('pairName').textContent,'Renamed');
  assert.equal(dialog.opens,1);
  assert.equal(actions.length,0);
  await Promise.all([$('accept').onclick(),$('accept').onclick()]);
  assert.deepEqual(actions,[{action:'approve',id:'one'}]);
  assert(!dialog.open);

  state.prompt={id:'two',address:'22:33',name:'PC',code:'000042'};
  await context.radioPoll();
  assert.equal($('code').hidden,false);
  assert.equal($('code').textContent,'000042');
  dialog.oncancel({preventDefault(){}});
  await tick();
  assert.deepEqual(actions.at(-1),{action:'reject',id:'two'});
  assert(!dialog.open);

  state.prompt={id:'three',address:'33:44',name:'PC'};
  await context.radioPoll();
  assert($('code').hidden);
  state.prompt=null;
  await context.radioPoll();
  assert(!dialog.open);
  assert.equal(actions.length,2);
  state.mode='source';
  state.prompt={id:'saved',address:'old',name:'Old phone',already_paired:true};
  dialog.showModal=()=>{throw Error('No modal support')};
  await context.radioPoll();
  assert.equal(dialog.className,'inline');
  assert(dialog.scrolled);
  assert.equal($('phone').textContent,'Old phone');
  assert.equal($('pairAddress').textContent,'old');
  await $('accept').onclick();
  assert.deepEqual(actions.pop(),{action:'approve',id:'saved'});
  assert.equal(dialog.className,'');
  assert(!('open' in dialog));
  state.mode=null;
  Object.assign(state.phone,{paired:true,trusted:false,connected:true,source_media:false});
  await context.radioPoll();
  assert.match($('progress').textContent,/Reconnect/);
  assert.match($('phone').textContent,/Media disconnected/);
  dialog.showModal=Element.prototype.showModal;
  state.prompt={id:'four',address:'33:44',name:'PC'};
  await context.radioPoll();
  offline=true;
  await context.radioPoll();
  assert(!dialog.open);
  assert.equal(actions.length,2);
  console.log('Pairing UI checks passed');
}
run().catch(e=>{ console.error(e); process.exitCode=1; });
