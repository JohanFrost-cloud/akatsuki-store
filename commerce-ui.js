
(()=>{'use strict';
 const $=id=>document.getElementById(id),dialog=$('daikoCommerceDialog'),content=$('dcContent'),form=$('dcOrderForm');
 if(!dialog||!content||typeof callAPI!=='function')return;
 let commerce=null,selectedService='',activeGame=null,loading=false,currentTab='services';
 const catalogue={
  services:[
   {icon:'◈',title:'Store admin bot',desc:'A Telegram storefront with an organised admin workspace.',bullets:['Product catalogue and inventory','Order intake, statuses and notifications','Payment-proof review and customer controls'],price:'Custom project quote'},
   {icon:'◈',title:'Telegram bot development',desc:'Practical bots for communities, businesses and workflows.',bullets:['Store / shop bots','Customer support and ticket bots','Order and booking bots','Channel and membership management','Custom commands, roles and automation'],price:'$3–$15'},
   {icon:'◈',title:'Website development',desc:'Responsive websites built around the goal of your business or project.',bullets:['Business and company websites','Portfolio and personal websites','Landing pages and campaign pages','Online catalogues and storefronts','Blogs and content websites','Booking and appointment websites','Dashboards and web applications','Custom multi-page websites'],price:'$30–$60'},
   {icon:'◈',title:'Telegram Mini Apps',desc:'Interactive web experiences connected to a Telegram bot and backend.',bullets:['Mini App storefronts','Membership and application portals','Booking and order systems','User profiles and dashboards'],price:'$10–$25'},
   {icon:'◈',title:'Automation & integrations',desc:'Connect services and remove repetitive manual work.',bullets:['API integrations','Workflow automation','Notifications and reporting','Data processing and admin tools'],price:'Custom quote'},
   {icon:'◈',title:'Android APK build',desc:'A real installable Android APK with scope, signing and delivery confirmed first.',price:'Custom quote'},
   {icon:'◈',title:'App promo video editing',desc:'CapCut-style promotional editing for an app; this is video editing, not APK modification.',price:'Custom quote'},
   {icon:'◈',title:'Cloud deployment',desc:'Deploy and configure an application, bot or backend. Provider usage is separate.',price:'Custom quote'}
  ],
  hosting:[
   {icon:'◈',title:'Kerit Cloud · bot hosting',desc:'Deployment setup in your own Kerit Cloud account. You contract with and pay Kerit Cloud directly; current provider terms and resource limits apply.',bullets:['Python / Node.js bot deployment','Environment and process setup','Restart and log configuration','Backup and monitoring options'],price:'Monthly hosting · quoted separately',link:'https://kerit.cloud/tos/'},
   {icon:'◈',title:'Fly.io · application hosting',desc:'Deploy an eligible app in your own Fly.io account. You contract with and pay Fly.io directly; DAIKO does not resell or sublicense Fly.io resources.',bullets:['App and API deployment','Secrets and environment configuration','Health checks and scaling','Persistent storage only when configured'],price:'Provider usage + setup · quoted separately',link:'https://www.fly.io/legal/acceptable-use-policy/'},
   {icon:'◈',title:'Cloudflare Tunnel',desc:'Configure your own eligible origin through outbound-only cloudflared connections in your Cloudflare account. This is secure routing, not a way to evade hosting-provider rules.',bullets:['Tunnel and hostname configuration','Origin service routing','Access policy and DNS setup','Health checks and troubleshooting'],price:'Setup service · hosting billed separately',link:'https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/'},
   {icon:'◈',title:'Website hosting & domain',desc:'Choose a suitable hosting setup for a static site, API-backed site or full web application.',bullets:['Domain and DNS setup','HTTPS and deployment','Backups and monitoring','Handover documentation'],price:'Monthly infrastructure · quoted separately'}
  ],
  cash:[
   {icon:'◈',title:'Telegram Bot',desc:'A custom bot for commands, forms, notifications, order intake or customer support.',price:'$3–$15',service:'Telegram Bot'},
   {icon:'◈',title:'Telegram Mini App',desc:'An interactive web app that opens inside Telegram and connects to a bot or backend.',price:'$10–$25',service:'Telegram Mini App'},
   {icon:'◈',title:'Website',desc:'A responsive landing page, portfolio or small business website.',price:'$30–$60',service:'Website'},
   {icon:'◈',title:'Android APK Build',desc:'A real installable Android APK. Scope, signing and delivery are confirmed first.',price:'Custom quote',service:'Android APK Build'},
   {icon:'◈',title:'App Promo Video Editing',desc:'CapCut-style app promotional video editing. This does not modify the APK.',price:'Custom quote',service:'App Promo Video Editing'},
   {icon:'◈',title:'AI Automation',desc:'Custom AI workflows, integrations and automation.',price:'Custom quote',service:'AI Automation'},
   {icon:'◈',title:'Cloud Deployment',desc:'Deploy and configure your application, bot or backend. Provider usage is separate.',price:'Custom quote',service:'Cloud Deployment'},
   {icon:'◈',title:'Custom Project',desc:'Describe what you need. Scope and quote are agreed before work begins.',price:'Custom quote',service:'Custom Project'}
  ]
 };
 const gameList=[
  {id:'color-rush',name:'Color Rush',desc:'Reflex and colour-switch challenge.',src:'./backups/color%20rush.html',icon:'◈'},
  {id:'sudoku',name:'Sudoku',desc:'Logic puzzle. Complete the board to submit a result.',src:'./backups/sudoku.html',icon:'◈'},
  {id:'t-rex',name:'T-Rex Runner',desc:'Avoid obstacles and build your distance.',src:'./backups/t%20rex.html',icon:'◈'},
  {id:'puzzle',name:'Reactor Challenge',desc:'Complete the interactive reactor event.',src:'./backups/yfvtug8iyghi79houhn.html',icon:'◈'}
 ];
 function el(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;}
 function intro(title,desc){const x=el('div','dc-section-intro');x.append(el('h3','',title),el('p','',desc));return x;}
 function card(item,actionLabel,handler){
  const c=el('article','dc-card');c.append(el('span','dc-icon',item.icon||'◈'),el('h4','',item.title),el('p','',item.desc));
  if(item.bullets){const ul=el('ul');item.bullets.forEach(t=>ul.append(el('li','',t)));c.append(ul);}
  c.append(el('div','dc-price',item.price||''));const b=el('button','',actionLabel);b.type='button';b.addEventListener('click',()=>handler(item));c.append(b);
  if(item.link){const a=el('a','dc-note','Provider policy / documentation ');a.href=item.link;a.target='_blank';a.rel='noopener noreferrer';c.append(a);}
  return c;
 }
 function setTab(tab){
  currentTab=tab;
  document.querySelectorAll('[data-dc-tab]').forEach(b=>b.setAttribute('aria-selected',String(b.dataset.dcTab===tab)));
  form.hidden=true;$('dcGameWrap').hidden=true;content.replaceChildren();
  if(tab==='services'){
   content.append(intro('Build something useful.','Select a service to start a structured project request. The final scope, timeline and price are confirmed before work begins.'));
   catalogue.services.forEach(x=>content.append(card(x,'Request project ',v=>openOrder(v.title))));
   content.append(el('div','dc-note','The Store admin bot is a service we can build for your shop. It is separate from the private DAIKO owner/admin controls.'));
  }else if(tab==='hosting'){
   content.append(intro('Hosting & deployment','Infrastructure costs are separate from development costs. Deployment is configured in your own provider account; you pay that provider directly. We confirm the plan, region, resource needs and recurring charge before setup.'));
   catalogue.hosting.forEach(x=>content.append(card(x,'Request hosting ',v=>openOrder(v.title))));
   content.append(el('div','dc-note','We will not bypass provider limits or acceptable-use rules. Cloudflare Tunnel is used only for legitimate origin connectivity.'));
  }else if(tab==='cash'){
   content.append(intro('Cash store','Development services are quoted separately from hosting and infrastructure. Starting prices are indicative, not guaranteed final prices.'));
   catalogue.cash.forEach(x=>content.append(card(x,'Get a quote ',v=>openOrder(v.service))));
  }else if(tab==='coins'){
   const bal=commerce?.account?.coins??0;
   content.append(intro('Coin store','Only approved coins can be spent. Game submissions remain pending until an administrator reviews them.'));
   content.append(card({icon:'◈',title:'One free digital service',desc:'Redeem 60 approved coins for one eligible starter service. The studio will confirm the scope and delivery terms with you.',price:'60 coins'},'Redeem 60 coins',redeem));
   const wallet=el('button','dc-action','Refresh wallet history');wallet.type='button';wallet.addEventListener('click',loadWallet);content.append(wallet);
   content.append(el('div','dc-note','Your current approved balance is '+Number(bal).toFixed(3)+' coins. Virtual coins have no cash value and cannot be withdrawn.'));
  }else if(tab==='premium'){
   content.append(intro('DAIKO Premium','A separate membership subscription—not a project fee and not hosting. Premium access is manually verified after payment.'));
   const premium=commerce?.account?.premium;
   const c=el('article','dc-card');c.append(el('span','dc-icon','✦'),el('h4','','DAIKO Premium Access'),el('p','','Unlock premium service tiers, priority project review and a DAIKO Premium profile badge for 30 days.'));
   const ul=el('ul');['Premium service access','Priority review queue','DAIKO Premium checkmark badge','30-day access period'].forEach(t=>ul.append(el('li','',t)));c.append(ul);
   c.append(el('div','dc-price',premium?'Active subscription':'$2 / 30 days'));
   const pay=el('button','','Pay $2 to @xF50EuhKy ');pay.type='button';pay.addEventListener('click',()=>telegramLink('https://t.me/xF50EuhKy'));c.append(pay);
   const verify=el('button','secondary','I have paid · open verification');verify.type='button';verify.addEventListener('click',submitPremium);c.append(verify);
   content.append(c);
   content.append(el('div','dc-note','After payment, open the DAIKO bot, tap “I have paid”, then send a transaction reference or screenshot. Premium activates only after the administrator verifies the payment. The badge is issued by DAIKO and is not Telegram’s official verification mark.'));
  }else if(tab==='games'){
   content.append(intro('Games & rewards','Start a server-issued session, play, then submit your result for review. Coins are credited only after admin approval.'));
   gameList.forEach(g=>{
    const enabled=commerce?.games?.[g.id]!==false;
    const c=card({icon:g.icon,title:g.name,desc:g.desc,price:enabled?'Reward subject to review':'Disabled by administrator'},enabled?'Start game':'Unavailable',()=>{if(enabled)startGame(g);});
    if(!enabled){const b=c.querySelector('button');if(b)b.disabled=true;}
    content.append(c);
   });
   content.append(el('div','dc-note','Anti-cheat checks include signed Telegram identity, server-created one-time sessions, expiry, replay prevention, score bounds and manual approval. A browser game score cannot be made fully tamper-proof.'));
  }
 }
 async function openOrder(service){
  selectedService=service;$('dcFormTitle').textContent=service;form.hidden=false;$('dcBrief').value='';$('dcBudget').value='';$('dcDeadline').value='';$('dcFormStatus').textContent='';
  form.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'});
 }
 function needAuth(){
  if(typeof hasAuth==='function'&&hasAuth())return true;
  if(typeof showBrowserLogin==='function')showBrowserLogin();
  $('dcFormStatus').textContent='Connect your Telegram account before submitting. If you are using a browser, sign in first.';
  return false;
 }
 async function loadCommerce(){
  if(!needAuth())return;
  try{
   commerce=await callAPI({action:'commerce'});
   if(currentTab==='games')setTab('games');
   $('dcCoins').textContent=Number(commerce.account.coins||0).toFixed(3)+' ◈';
   $('dcPending').textContent=(commerce.pending_game_rewards||0)+' game reward(s) pending review';
   $('dcPremiumBadge').hidden=!commerce.account.premium;
   $('dcPremiumBadge').textContent=commerce.account.premium?'✓ DAIKO PREMIUM':'';
  }catch(e){$('dcPending').textContent='Account data unavailable: '+e.message;}
 }
 async function loadWallet(){
  if(!needAuth())return;
  try{
   const w=await callAPI({action:'wallet'});content.replaceChildren(intro('Wallet history','Approved ledger entries only.'));
   if(!w.transactions.length)content.append(el('div','dc-note','No coin transactions yet.'));
   w.transactions.forEach(t=>{const sign=t.delta_milli>=0?'+':'';const c=el('article','dc-card');c.append(el('h4','',t.reason),el('p','',new Date(t.created_at*1000).toLocaleString()),el('div','dc-price',sign+(t.delta_milli/1000).toFixed(3)+' coins'));content.append(c);});
  }catch(e){content.append(el('div','dc-note',e.message));}
 }
 async function redeem(){
  if(!needAuth())return;
  try{
   const r=await callAPI({action:'redeem',item:'free-service'});
   $('dcPending').textContent=r.message||'Redemption submitted.';
   await loadCommerce();
  }catch(e){$('dcPending').textContent=e.message;}
 }
 async function submitPremium(){
  if(!needAuth())return;
  try{
   const r=await callAPI({action:'premium_request'});
   $('dcPending').textContent=r.message||'Payment verification request created.';
   if(r.bot_url)telegramLink(r.bot_url);
  }catch(e){$('dcPending').textContent=e.message;}
 }
 $('dcOrderForm').addEventListener('submit',async e=>{
  e.preventDefault();if(loading||!needAuth())return;
  const brief=$('dcBrief').value.trim(),budget=$('dcBudget').value.trim(),deadline=$('dcDeadline').value.trim();
  if(brief.length<10){$('dcFormStatus').textContent='Please add at least 10 characters describing the project.';return;}
  loading=true;$('dcFormSubmit').disabled=true;$('dcFormStatus').textContent='Sending securely…';
  try{
   const request_id=crypto.randomUUID?.()||Date.now()+'-'+Math.random().toString(36).slice(2);
   const r=await callAPI({action:'catalog_order',request_id,service_name:selectedService,brief,budget,deadline});
   $('dcFormStatus').textContent=r.message||'Request received.';
   if(typeof statusMessage==='function')statusMessage(r.message||'Project request received.');
   $('dcOrderForm').reset();$('dcOrderForm').hidden=true;
   if(tg?.HapticFeedback)tg.HapticFeedback.notificationOccurred('success');
   window.dispatchEvent(new Event('ak-profile-refresh'));
  }catch(err){$('dcFormStatus').textContent='Could not submit: '+err.message;}
  finally{loading=false;$('dcFormSubmit').disabled=false;}
 });
 $('dcFormCancel').addEventListener('click',()=>{form.hidden=true;});
 async function startGame(g){
  if(!needAuth())return;
  if(activeGame){$('dcGameStatus').textContent='Close the current game first.';return;}
  try{
   const r=await callAPI({action:'game_start',game:g.id});
   activeGame={game:g.id,session_id:r.session_id,submitting:false};
   $('dcGameTitle').textContent=g.name;$('dcGameStatus').textContent='Session started. Complete the game to submit your result.';
   $('dcGameFrame').src=g.src;$('dcGameWrap').hidden=false;$('dcGameWrap').scrollIntoView({behavior:'smooth',block:'start'});
  }catch(e){$('dcGameStatus').textContent='Could not start game: '+e.message;}
 }
 $('dcGameClose').addEventListener('click',()=>{activeGame=null;$('dcGameFrame').src='about:blank';$('dcGameWrap').hidden=true;});
 window.addEventListener('message',async e=>{
  if(e.origin!==location.origin||e.source!==$('dcGameFrame').contentWindow)return;
  const d=e.data;if(!d||d.type!=='daiko-game-result'||!activeGame||activeGame.submitting||d.game!==activeGame.game)return;
  activeGame.submitting=true;$('dcGameStatus').textContent='Submitting result for server review…';
  try{
   const r=await callAPI({action:'game_submit',game:activeGame.game,session_id:activeGame.session_id,score:Number(d.score)||0,distance_m:Number(d.distance_m)||0,duration_s:Number(d.duration_s)||0});
   $('dcGameStatus').textContent='Result received. Proposed reward: '+Number(r.proposed_coins||0).toFixed(3)+' coins. Pending administrator approval; not yet spendable.';
   if(tg?.HapticFeedback)tg.HapticFeedback.notificationOccurred('success');
   activeGame=null;await loadCommerce();
  }catch(err){$('dcGameStatus').textContent='Result could not be accepted: '+err.message;activeGame=null;}
 });
 document.querySelectorAll('[data-dc-tab]').forEach(b=>b.addEventListener('click',()=>setTab(b.dataset.dcTab)));
 $('daikoCommerceOpen')?.addEventListener('click',()=>{setTab('services');dialog.showModal();loadCommerce();});
 $('daikoGamesOpen')?.addEventListener('click',()=>{setTab('games');dialog.showModal();loadCommerce();});
 $('dcClose').addEventListener('click',()=>{dialog.close();if(activeGame){activeGame=null;$('dcGameFrame').src='about:blank';$('dcGameWrap').hidden=true;}});
 dialog.addEventListener('click',e=>{if(e.target===dialog){dialog.close();if(activeGame){activeGame=null;$('dcGameFrame').src='about:blank';$('dcGameWrap').hidden=true;}}});
 window.addEventListener('ak-profile-refresh',()=>{
  if(!hasAuth())return;
  callAPI({action:'commerce'}).then(r=>{
   commerce=r;$('dcCoins').textContent=Number(r.account.coins||0).toFixed(3)+' ◈';$('dcPending').textContent=(r.pending_game_rewards||0)+' game reward(s) pending review';$('dcPremiumBadge').hidden=!r.account.premium;
   const name=$('akName');if(name){let badge=document.getElementById('dcProfileBadge');if(r.account.premium){if(!badge){badge=el('span','dc-verified','✓ DAIKO PREMIUM');badge.id='dcProfileBadge';badge.title='DAIKO-issued premium membership badge; not Telegram verification.';name.append(badge);}}else badge?.remove();}
   const settingsBadge=$('akSettingsVerified');if(settingsBadge)settingsBadge.textContent='TELEGRAM SESSION';
   let meta=document.getElementById('dcProfileMeta');if(!meta&&$('akProfile')){meta=el('p','dc-profile-meta');meta.id='dcProfileMeta';$('akProfile').append(meta);}if(meta)meta.textContent=Number(r.account.coins||0).toFixed(3)+' approved coins · '+(r.account.premium?'DAIKO Premium active':'Standard account');
  }).catch(()=>{});
 });
 if(hasAuth())window.dispatchEvent(new Event('ak-profile-refresh'));
 setTab('services');
})();
