const $ = (s, root=document) => root.querySelector(s);
const esc = (v='') => String(v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const savedPageNames=['Overview','Discover','Story studio','Schedule','Analytics','Settings','Premium'];
function restoredPage(){try{const page=sessionStorage.getItem('reen-current-page');return savedPageNames.includes(page)?page:'Overview'}catch{return 'Overview'}}
const app = { page:restoredPage(), settings:{}, stories:[], items:[], dashboardItems:[], discoverPage:1, discoverPerPage:5, showAllNiches:false, current:null, me:null, youtube:null, onboardingComplete:false, ai:false };
const CAST_OPTIONS=['Narrator','Story subject','Historian','Local witness','Investigator','Local guide'];
const overviewHTML = $('.content').innerHTML;
const toast = msg => { const t=$('#toast'); t.textContent=msg; t.classList.add('show'); setTimeout(()=>t.classList.remove('show'),2800); };
async function api(path, options={}) {
  const res=await fetch(path,{...options,headers:{'Content-Type':'application/json',...(options.headers||{})}});
  const data=await res.json().catch(()=>({error:'Server returned an unreadable response.'}));
  if(!res.ok){const err=new Error(data.error||`Request failed (${res.status})`);err.status=res.status;throw err;}
  return data;
}
const authStyle=document.createElement('style');authStyle.textContent=`body:not(.authenticated) .shell{display:none}body.authenticated .auth-screen{display:none}.auth-screen{min-height:100vh;display:grid;place-items:center;padding:24px;background:radial-gradient(ellipse at 20% 10%,#e7efdd 0,transparent 40%),#f7f8f6}.auth-card{width:min(420px,100%);background:#fff;border:1px solid #e9edea;border-radius:16px;padding:30px;box-shadow:0 18px 60px #14261a12}.auth-brand{font:800 24px Manrope,sans-serif;letter-spacing:-1px;margin-bottom:27px;display:flex;align-items:center;gap:9px}.auth-brand .mark{display:inline-grid}.auth-card h1{font:700 23px Manrope;letter-spacing:-.5px;margin:0 0 8px}.auth-card p{font-size:12px;line-height:1.6;color:#78847c;margin:0 0 22px}.auth-card form{display:grid;gap:13px}.auth-card label{display:grid;gap:7px;font-size:10px;font-weight:700;color:#65736a}.auth-card input{padding:11px;border:1px solid #e2e8e3;border-radius:8px;outline:none}.auth-card input:focus{border-color:#7da18b}.password-entry{position:relative;display:flex;align-items:center}.password-entry input{width:100%;padding-right:54px}.password-visibility{position:absolute;right:7px;top:50%;transform:translateY(-50%);border:0;background:transparent;color:#286d52;font-size:10px;font-weight:700;padding:5px;cursor:pointer}.password-visibility:focus-visible{outline:2px solid #7da18b;border-radius:4px}.auth-card .primary{margin-top:5px}.auth-card .primary:disabled{opacity:.55;cursor:not-allowed}.password-checks{display:grid;gap:6px;margin:-5px 0 0;padding:0;list-style:none}.password-check{display:flex;align-items:center;gap:7px;color:#87928b;font-size:10px}.password-check .check-icon{width:16px;height:16px;border:1px solid #cbd3cc;border-radius:50%;display:grid;place-items:center;font-size:10px}.password-check.valid{color:#28764f}.password-check.valid .check-icon{background:#e7f4eb;border-color:#65a77d;color:#28764f}.auth-switch{border:0;background:transparent;color:#286d52;font-size:11px;font-weight:600;margin-top:16px;padding:4px}.auth-error{color:#a34835;font-size:11px;min-height:16px}.auth-foot{font-size:10px!important;margin:18px 0 0!important}`;document.head.appendChild(authStyle);
const googleAuthStyle=document.createElement('style');googleAuthStyle.textContent='.auth-divider{display:flex;align-items:center;gap:12px;margin:16px 0 12px;color:#9aa49d;font-size:9px;font-weight:700}.auth-divider:before,.auth-divider:after{content:"";height:1px;background:#e9edea;flex:1}.google-auth{width:100%;min-height:42px;display:flex;align-items:center;justify-content:center;gap:10px;border:1px solid #dfe5e0;border-radius:8px;background:#fff;color:#27362e;font-size:11px;font-weight:600;cursor:pointer}.google-auth:hover{background:#f8faf8}.google-auth:focus-visible{outline:2px solid #7da18b;outline-offset:2px}.google-mark{font:700 18px Arial,sans-serif;background:conic-gradient(from -45deg,#4285f4 0 25%,#34a853 25% 45%,#fbbc05 45% 68%,#ea4335 68% 86%,#4285f4 86%);background-clip:text;-webkit-text-fill-color:transparent}';document.head.appendChild(googleAuthStyle);
const navStyle=document.createElement('style');navStyle.textContent='.sidebar{display:none!important}.main{width:100%;min-width:0}.topbar{padding:0 30px}.top-left,.top-brand{display:flex;align-items:center}.top-left{gap:18px}.top-brand{gap:8px;font:800 19px Manrope,sans-serif;letter-spacing:-.8px;color:#203129}.top-brand .mark{width:27px;height:27px;border-radius:9px}.topright{gap:11px}.connect-top{border:1px solid #dce7df;background:#f8faf7;color:#286d52;border-radius:8px;padding:8px 10px;font-size:10px;font-weight:700}.top-user{max-width:190px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#718077;font-size:10px}.signout-top{border:0;border-radius:50%;background:#f2f5f2;width:32px;height:32px;color:#526259;font-size:15px}.content{padding-bottom:125px}.bottom-nav{position:fixed;z-index:4;left:50%;bottom:calc(13px + env(safe-area-inset-bottom));transform:translateX(-50%);width:min(620px,calc(100vw - 28px));display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:4px;padding:7px;background:#17221e;color:#dce5df;border:1px solid #34443b;border-radius:16px;box-shadow:0 10px 35px #101b1650}.bottom-nav>button,.more-holder>button{border:0;background:transparent;color:#b6c4bb;border-radius:10px;min-width:0;padding:7px 5px;display:grid;justify-items:center;gap:3px}.bottom-nav button>span{font-size:17px;line-height:18px}.bottom-nav button>small{font-size:9px;white-space:nowrap}.bottom-nav button:hover,.bottom-nav button.active,.more-holder>button.active{background:#2a3a31;color:#fff}.bottom-nav button.active>span{color:#d8f078}.more-holder{position:relative;min-width:0}.more-holder>button{width:100%;height:100%}.more-dropdown{display:none;position:absolute;bottom:calc(100% + 12px);right:0;width:190px;padding:7px;background:#fff;color:#24332b;border:1px solid #e6ebe7;border-radius:12px;box-shadow:0 12px 38px #17251d25}.more-dropdown.open{display:grid}.more-dropdown button{border:0;background:transparent;text-align:left;padding:10px;border-radius:7px;color:#34443b;font-size:11px}.more-dropdown button:hover{background:#f1f5ef}.more-dropdown hr{border:0;border-top:1px solid #e9edea;width:100%}.toast{bottom:100px}.settings-account{display:flex;justify-content:space-between;align-items:center;padding:16px 20px;border-bottom:1px solid #edf0ed}.settings-account strong{font-size:12px}.settings-account small{display:block;color:#87928b;font-size:10px;margin-top:4px}.plan-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.plan-card{background:#fff;border:1px solid #e6ebe7;border-radius:12px;padding:19px;box-shadow:var(--shadow)}.plan-card.current{border-color:#83a992;box-shadow:0 0 0 2px #e8f0e9}.plan-card h3{font:700 15px Manrope;margin:0 0 7px}.plan-card p{font-size:11px;line-height:1.5;color:#7c8880}.plan-card ul{padding-left:17px;color:#59675e;font-size:10px;line-height:2.1;min-height:84px}.plan-state{display:inline-block;border-radius:20px;padding:5px 8px;background:#eef4e9;color:#41684c;font-size:9px;font-weight:700}.coming-soon{background:#f5f7f4;color:#87928b;border:0;box-shadow:none}@media(max-width:700px){.topbar{height:58px;padding:0 14px}.top-left{gap:8px}.top-brand{font-size:16px}.top-brand .mark{width:25px;height:25px}.topright{gap:6px}.top-user,.connect-top{display:none}.topright .bell{width:30px;height:30px}.signout-top{width:30px;height:30px}.content{padding:22px 15px 120px}.plan-grid{grid-template-columns:1fr}.plan-card ul{min-height:0}.bottom-nav{bottom:calc(8px + env(safe-area-inset-bottom));padding:5px}.bottom-nav>button,.more-holder>button{padding:6px 2px}.bottom-nav button>small{font-size:8px}.toast{bottom:88px}}';document.head.appendChild(navStyle);
function showAuth(mode='login',error=''){
  document.body.classList.remove('authenticated');
  const signup=mode==='signup';
  $('#authScreen').innerHTML=`<div class="auth-card"><div class="auth-brand"><span class="mark">r</span> reen</div><h1>${signup?'Create your workspace':'Welcome back'}</h1><p>${signup?'Start with a private workspace for your channel. Your stories and settings are only visible to your account.':'Sign in to continue to your creator workspace.'}</p><form id="authForm">${signup?'<label>WORKSPACE NAME<input name="workspace" required maxlength="80" placeholder="e.g. Reen Studio"></label>':''}<label>EMAIL<input name="email" type="email" autocomplete="email" required placeholder="you@example.com"></label><label>PASSWORD<div class="password-entry"><input id="authPassword" name="password" type="password" autocomplete="${signup?'new-password':'current-password'}" minlength="${signup?'8':'1'}" required placeholder="${signup?'At least 8 characters':'Your password'}"><button class="password-visibility" id="authPasswordToggle" type="button" aria-label="Show password" aria-pressed="false">Show</button></div></label>${signup?'<label>CONFIRM PASSWORD<div class="password-entry"><input id="authPasswordConfirm" name="confirm_password" type="password" autocomplete="new-password" minlength="8" required placeholder="Enter your password again"><button class="password-visibility" id="authPasswordConfirmToggle" type="button" aria-label="Show confirmation password" aria-pressed="false">Show</button></div></label><ul class="password-checks" aria-live="polite"><li class="password-check" data-password-check="length"><span class="check-icon">•</span><span>At least 8 characters</span></li><li class="password-check" data-password-check="uppercase"><span class="check-icon">•</span><span>At least one uppercase letter</span></li><li class="password-check" data-password-check="number"><span class="check-icon">•</span><span>At least one number</span></li><li class="password-check" data-password-check="special"><span class="check-icon">•</span><span>At least one special character</span></li><li class="password-check" data-password-check="match"><span class="check-icon">•</span><span>Passwords match</span></li></ul>':''}<div class="auth-error">${esc(error)}</div><button class="primary" type="submit" ${signup?'disabled':''}>${signup?'Create account':'Sign in'} →</button></form><div class="auth-divider"><span>OR</span></div><button class="google-auth" id="googleAuth" type="button"><span class="google-mark" aria-hidden="true">G</span>Continue with Google</button><button class="auth-switch" id="authToggle">${signup?'Already have an account? Sign in':'New to Reen? Create an account'}</button><p class="auth-foot">Each account starts with its own private workspace. Team invites and channel connections are coming next.</p></div>`;
  $('#authToggle').onclick=()=>showAuth(signup?'login':'signup');
  $('#googleAuth').onclick=()=>{window.location.href='/api/auth/google'};
  const addVisibilityToggle=(input,button)=>{if(!input||!button)return;button.onclick=()=>{const visible=input.type==='password';input.type=visible?'text':'password';button.textContent=visible?'Hide':'Show';button.setAttribute('aria-label',visible?'Hide password':'Show password');button.setAttribute('aria-pressed',String(visible))}};
  addVisibilityToggle($('#authPassword'),$('#authPasswordToggle'));
  addVisibilityToggle($('#authPasswordConfirm'),$('#authPasswordConfirmToggle'));
  if(signup){const password=$('#authPassword'),confirm=$('#authPasswordConfirm'),button=$('#authForm button[type=submit]');const updateChecks=()=>{const value=password.value,checks={length:value.length>=8,uppercase:/[A-Z]/.test(value),number:/[0-9]/.test(value),special:/[^A-Za-z0-9\s]/.test(value),match:confirm.value.length>0&&confirm.value===value};for(const [key,valid] of Object.entries(checks)){const item=$(`[data-password-check="${key}"]`);item.classList.toggle('valid',valid);item.querySelector('.check-icon').textContent=valid?'✓':'•'}button.disabled=!Object.values(checks).every(Boolean)};password.addEventListener('input',updateChecks);confirm.addEventListener('input',updateChecks)}
  $('#authForm').onsubmit=async e=>{e.preventDefault();const button=e.currentTarget.querySelector('button[type=submit]');button.disabled=true;button.textContent='Working…';const form=Object.fromEntries(new FormData(e.currentTarget));try{await api(signup?'/api/signup':'/api/login',{method:'POST',body:JSON.stringify(form)});await refreshState();toast(signup?'Your private workspace is ready':'Signed in');}catch(err){const errorBox=$('#authForm .auth-error');if(errorBox)errorBox.textContent=err.message;}finally{const b=$('#authForm button[type=submit]');if(b){b.textContent=signup?'Create account →':'Sign in →';if(signup){const password=$('#authPassword')?.value||'',confirm=$('#authPasswordConfirm')?.value||'',valid=password.length>=8&&/[A-Z]/.test(password)&&/[0-9]/.test(password)&&/[^A-Za-z0-9\s]/.test(password)&&password===confirm;b.disabled=!valid}else b.disabled=false}}};
}
function showAuthenticated(me){
  document.body.classList.add('authenticated');
  if(me){app.me=me;$('#userLabel').childNodes[0].textContent=me.email;$('#workspaceLabel').textContent=me.workspace+' · '+me.role;$('#topUser').textContent=me.workspace+' · '+me.email}
  if($('#connectTop'))$('#connectTop').textContent=app.youtube?.connected?'✓ YouTube connected':'＋ Connect YouTube';
  if($('#connect'))$('#connect').textContent=app.youtube?.connected?'✓ '+app.youtube.channel.channel_title:'＋ Connect YouTube channel';
}
function setPage(name) {
  app.page=name; $('#crumb').textContent=name;
  if(app.me&&name!=='Onboarding')window.trackReenPageView?.(name);
  try{if(name!=='Onboarding')sessionStorage.setItem('reen-current-page',name)}catch{}
  document.body.classList.toggle('onboarding',name==='Onboarding');
  document.querySelectorAll('.bottom-nav [data-page]').forEach(b=>b.classList.toggle('active',b.dataset.page===name));
  $('#moreMenu').classList.toggle('active',['Analytics','Settings','Premium'].includes(name));$('#moreMenu').setAttribute('aria-expanded','false');$('#moreDropdown').classList.remove('open');
  if(name==='Overview') return renderOverview();
  if(name==='Discover') return renderDiscover();
  if(name==='Story studio') return renderStudio();
  if(name==='Schedule') return renderSchedule();
  if(name==='Analytics') return renderAnalytics();
  if(name==='Settings') return renderSettings();
  if(name==='Premium') return renderPremium();
  if(name==='Onboarding') return renderOnboarding();
}
function countOpen(){return app.stories.filter(s=>!['Scheduled','Published'].includes(s.status)).length}
function renderOverview(){
  // Keep the designed dashboard from the initial prototype, while binding it to stored data.
  const c=$('.content'); if(!$('#progressCount')) c.innerHTML=overviewHTML;
  $('#ideasCount').textContent=app.stories.length; $('#progressCount').textContent=countOpen();
  const scheduled=app.stories.filter(s=>s.status==='Scheduled'); $('#scheduledCount').textContent=scheduled.length;
  $('#sourcesCount').textContent=app.stories.reduce((n,s)=>n+(s.sources||[]).length,0);
  $('#nicheSummary').textContent=app.settings.niche||'Choose a niche in settings.';$('#nicheRegion').textContent=app.settings.region||'—';$('#nicheLanguage').textContent=app.settings.language||'—';
  const names=['M','T','W','T','F','S','S'], now=new Date(), monday=new Date(now);monday.setDate(now.getDate()-((now.getDay()+6)%7));
  $('#calendarMonth').textContent=monday.toLocaleDateString(undefined,{month:'long',year:'numeric'});
  const isoDay=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
  const days=Array.from({length:7},(_,i)=>{const d=new Date(monday);d.setDate(monday.getDate()+i);return d});
  const localScheduleDay=s=>{const d=new Date(s.publish_at);return isNaN(d)?'':isoDay(d)};
  $('#calendarWeek').innerHTML=names.map(n=>`<span class="dayname">${n}</span>`).join('')+days.map(d=>{const key=isoDay(d),mark=scheduled.some(s=>s.publish_at&&localScheduleDay(s)===key);return `<span class="day ${key===isoDay(now)?'today':''} ${mark?'marked':''}">${d.getDate()}</span>`}).join('');
  const weekCount=scheduled.filter(s=>{const k=localScheduleDay(s);return k&&k>=isoDay(monday)&&k<=isoDay(days[6])}).length;
  $('#calendarNote').innerHTML=`<span class="dot"></span> ${weekCount} video${weekCount===1?'':'s'} scheduled this week`;
  const rows=$('#queueRows'); rows.innerHTML=app.stories.slice(0,6).map((s,i)=>`<div class="queue-row" data-story="${s.id}"><div class="thumb ${i%3===1?'gold':i%3===2?'blue':''}">✳</div><div><div class="queue-title">${esc(s.title)}</div><div class="queue-sub">${esc(s.format)}${s.sources.length?' · '+s.sources.length+' source(s)':''}</div></div><div class="status ${s.status==='Ready to schedule'?'ready':''}"><b>${esc(s.status)}</b></div><div class="scheduled">${s.publish_at?'Scheduled '+esc(s.publish_at):'Updated '+new Date(s.updated_at).toLocaleDateString()}</div><button class="more" data-open="${s.id}">···</button></div>`).join('')||'<div class="empty">No stories yet. Start with an idea or discover a current story.</div>';
  rows.querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>openStory(+b.dataset.open));
  $('#newStory').onclick=()=>openModal(); $('#nicheSettings').onclick=()=>setPage('Settings');
  document.querySelectorAll('[data-goto]').forEach(b=>b.onclick=()=>setPage(b.dataset.goto));
  loadDashboardTrends();
}
async function loadDashboardTrends(){
  const box=$('#trends');if(!box)return;
  box.innerHTML='<div class="empty">Finding current stories for '+esc(app.settings.niche||'your niche')+'…</div>';
  try{
    const d=await api('/api/discover');app.dashboardItems=d.items||[];
    $('#dashboardTrendNote').textContent='Recent news coverage signals for '+(app.settings.niche||'your niche')+'; not YouTube view rankings.';
    if(!app.dashboardItems.length){box.innerHTML='<div class="empty">No recent stories found for this niche. Try another niche or refresh Discover.</div>';return}
    box.innerHTML=app.dashboardItems.slice(0,4).map((x,i)=>`<div class="trend"><div class="trendnum">${String(i+1).padStart(2,'0')}</div><div><div class="trend-title">${esc(x.title)}</div><div class="trend-meta"><span>${esc(x.source||'News source')}</span><span>${esc(x.published||'Recent coverage')}</span></div><button class="linkbtn dashboard-use" data-index="${i}">Use this story →</button></div><span class="badge">Story lead</span></div>`).join('');
    box.querySelectorAll('.dashboard-use').forEach(b=>b.onclick=()=>{app.items=app.dashboardItems;createFromFeed(+b.dataset.index)});
  }catch(e){box.innerHTML=`<div class="empty error">${esc(e.message)}<br><button class="smallbtn" id="retryDashboard">Retry</button></div>`;$('#retryDashboard').onclick=loadDashboardTrends}
}
function basePage(kicker,title,desc,action=''){
  $('.content').dataset.dashboard='true';
  $('.content').innerHTML=`<section class="welcome"><div><div class="eyebrow">${kicker}</div><h1>${title}</h1><p>${desc}</p></div>${action}</section><div id="pageBody"></div>`;
}
const NICHE_IDEAS=[
  ['Forgotten history','Lost places, overlooked events, and the people history left out'],
  ['Unsolved mysteries','Documented puzzles, strange events, and evidence-led investigations'],
  ['African history & kingdoms','Empires, trade routes, inventions, and local histories'],
  ['Science discoveries','New research, unexpected inventions, and the people behind them'],
  ['Nature’s hidden stories','Animal behavior, ecosystems, and unusual natural phenomena'],
  ['Ancient engineering','How past societies built, moved, and made remarkable things'],
  ['Remarkable biographies','True stories of people whose choices changed their communities'],
  ['Folklore & legends','Traditional stories, their origins, and what they mean to communities']
];
function nicheCardsHtml(ideas){const visible=app.showAllNiches?ideas:ideas.slice(0,3);return visible.map(({name,description})=>`<button class="niche-option ${app.settings.niche===name?'chosen':''}" data-niche="${esc(name)}"><strong>${esc(name)}</strong><span>${esc(description)}</span><small>${app.settings.niche===name?'Selected niche':'Choose niche →'}</small></button>`).join('')}
function bindNicheCards(){document.querySelectorAll('[data-niche]').forEach(b=>b.onclick=()=>selectNiche(b.dataset.niche))}
function renderOnboarding(){
  basePage('Welcome to Reen','Choose your preferred niche','This choice personalizes the stories Reen finds and the scripts it creates. You can change it later in Settings.');
  const ideas=app.nicheIdeas||NICHE_IDEAS.map(([name,description])=>({name,description}));
  $('#pageBody').innerHTML=`<section class="panel niche-picker"><div class="panel-head"><div><h2>Pick a starting niche</h2><p>Choose one now to finish setting up your workspace.</p></div><button class="linkbtn" id="generateNiches">✳ Generate ideas</button></div><div id="nicheStatus" class="muted"></div><div class="niche-grid">${nicheCardsHtml(ideas)}</div>${ideas.length>3?`<div class="niche-more-wrap"><button class="secondary" id="moreNiches">${app.showAllNiches?'Show fewer niches':'See more niches'}</button></div>`:''}<form id="customNicheForm" class="custom-niche-form"><label for="customNiche">OR ENTER YOUR OWN NICHE</label><div><input id="customNiche" maxlength="160" placeholder="e.g. Forgotten architecture in West Africa"><button class="primary">Use this niche →</button></div></form></section>`;
  bindNicheCards();$('#generateNiches').onclick=generateNicheIdeas;
  if($('#moreNiches'))$('#moreNiches').onclick=()=>{app.showAllNiches=!app.showAllNiches;$('.niche-grid').innerHTML=nicheCardsHtml(ideas);$('#moreNiches').textContent=app.showAllNiches?'Show fewer niches':'See more niches';bindNicheCards()};
  $('#customNicheForm').onsubmit=e=>{e.preventDefault();const value=$('#customNiche').value.trim();if(value)selectNiche(value);else toast('Enter a niche to continue')};
}
function renderDiscover(){
  basePage('Find your next series','Choose a niche','Pick a subject you want to build a channel around. Reen will find recent story leads for it.');
  const ideas=app.nicheIdeas||NICHE_IDEAS.map(([name,description])=>({name,description}));
  $('#pageBody').innerHTML=`<section class="panel niche-picker"><div class="panel-head"><div><h2>Niche ideas</h2><p>Generate tailored ideas or pick a starting point. You can also enter a custom niche in settings.</p></div><div><button class="linkbtn" id="generateNiches">✳ Generate ideas</button><button class="linkbtn" id="editNiche">Custom niche →</button></div></div><div id="nicheStatus" class="muted"></div><div class="niche-grid">${nicheCardsHtml(ideas)}</div>${ideas.length>3?`<div class="niche-more-wrap"><button class="secondary" id="moreNiches">${app.showAllNiches?'Show fewer niches':'See more niches'}</button></div>`:''}</section><div class="panel discover-panel"><div class="panel-head"><div><h2>Story opportunities for: ${esc(app.settings.niche||'your niche')}</h2><p id="feedNote">Recent coverage leads from news sources. Open the sources and check the facts.</p></div><button class="linkbtn" id="discoverNow">↻ Refresh stories</button></div><div id="discoverResults" class="results"><div class="empty">Loading stories…</div></div></div>`;
  $('#editNiche').onclick=()=>setPage('Settings'); $('#discoverNow').onclick=loadDiscover; $('#generateNiches').onclick=generateNicheIdeas;
  bindNicheCards();if($('#moreNiches'))$('#moreNiches').onclick=()=>{app.showAllNiches=!app.showAllNiches;$('.niche-grid').innerHTML=nicheCardsHtml(ideas);$('#moreNiches').textContent=app.showAllNiches?'Show fewer niches':'See more niches';bindNicheCards()};
  loadDiscover();
}
async function generateNicheIdeas(){const b=$('#generateNiches'),status=$('#nicheStatus');b.disabled=true;status.textContent='Creating niche ideas for your audience and region…';try{const d=await api('/api/niche-ideas',{method:'POST',body:'{}'});app.nicheIdeas=d.ideas;if(app.page==='Onboarding')renderOnboarding();else renderDiscover();toast('Niche ideas are ready')}catch(e){status.textContent=e.message;b.disabled=false}}
async function selectNiche(niche){try{const d=await api('/api/settings',{method:'POST',body:JSON.stringify({niche})});app.settings=d.settings;if(app.page==='Onboarding'){await refreshState(false);toast('Niche saved. Here are story leads for your choice.');setPage('Discover')}else{app.onboardingComplete=true;toast('Niche selected. Finding story leads…');renderDiscover()}}catch(e){toast(e.message)}}
async function loadDiscover(){
  const box=$('#discoverResults'); if(!box)return; box.innerHTML='<div class="empty">Searching recent coverage…</div>';
  try{const d=await api('/api/discover'); app.items=d.items||[]; app.discoverPage=1; $('#feedNote').textContent=d.note||'';renderDiscoverResults();
  }catch(e){box.innerHTML=`<div class="empty error">${esc(e.message)}<br><button class="smallbtn" id="retryFeed">Try again</button></div>`;$('#retryFeed').onclick=loadDiscover;}
}
function renderDiscoverResults(){
  const box=$('#discoverResults');if(!box)return;
  const totalPages=Math.max(1,Math.ceil(app.items.length/app.discoverPerPage)),page=Math.min(app.discoverPage,totalPages),start=(page-1)*app.discoverPerPage;
  const visible=app.items.slice(start,start+app.discoverPerPage);
  if(!app.items.length){box.innerHTML='<div class="empty">No recent matches found. Try a broader niche in settings.</div>';return}
  box.innerHTML=visible.map((x,offset)=>{const i=start+offset;return `<article class="result"><div class="result-num">${String(i+1).padStart(2,'0')}</div><div><h3>${esc(x.title)}</h3><p>${esc(x.description||'No summary supplied by the feed.')}</p><div class="trend-meta"><span>${esc(x.source)}</span><span>${esc(x.published)}</span></div><a href="${safeUrl(x.url)}" target="_blank" rel="noopener">Open source ↗</a></div><button class="smallbtn use-story" data-index="${i}">Choose story</button></article>`}).join('')+`<nav class="pagination" aria-label="Story result pages"><button class="secondary" id="prevPage" ${page===1?'disabled':''}>← Previous</button><span>Page ${page} of ${totalPages} · ${app.items.length} stories</span><button class="secondary" id="nextPage" ${page===totalPages?'disabled':''}>Next →</button></nav>`;
  box.querySelectorAll('.use-story').forEach(b=>b.onclick=()=>createFromFeed(+b.dataset.index));
  $('#prevPage').onclick=()=>{if(app.discoverPage>1){app.discoverPage--;renderDiscoverResults()}};
  $('#nextPage').onclick=()=>{if(app.discoverPage<totalPages){app.discoverPage++;renderDiscoverResults()}};
}
function safeUrl(raw){try{const u=new URL(raw);return ['https:','http:'].includes(u.protocol)?esc(u.href):'#'}catch{return '#'}}
async function createFromFeed(i){const x=app.items[i];try{const d=await api('/api/stories',{method:'POST',body:JSON.stringify({title:x.title,format:'Long-form · 6–8 minutes',sources:[x]})});app.stories.unshift(d.story);openStory(d.story.id);toast('Story selected. Reen is writing the niche-specific script…');await makeDraft()}catch(e){toast(e.message)}}
function renderStudio(){
  basePage('Story studio','Make the story yours','Develop a sourced idea into an original script. Review facts and edit before publishing.','<button class="primary" id="studioNew">＋ New story</button>');
  const cards=app.stories.map(s=>`<button class="story-card" data-open="${s.id}"><span class="badge">${esc(s.status)}</span><strong>${esc(s.title)}</strong><small>${esc(s.format)} · ${s.sources.length} source(s)</small><span class="open-label">${s.script?'Continue editing →':'Open story →'}</span></button>`).join('');
  $('#pageBody').innerHTML=`<div class="studio-layout"><div class="story-list">${cards||'<div class="empty">No drafts yet. Create one or choose a lead in Discover.</div>'}</div><div class="panel editor-placeholder"><div class="empty">Choose a story to open its research and script editor.</div></div></div>`;
  $('#studioNew').onclick=()=>openModal(); $('#pageBody').querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>openStory(+b.dataset.open));
}
function openStory(id){
  const s=app.stories.find(x=>x.id===id); if(!s)return; app.current=s;
  try{sessionStorage.setItem('reen-current-story',String(id))}catch{}
  if(app.page!=='Story studio') setPage('Story studio');
  // Render studio first, then place the editor alongside the saved-story list.
  const layout=$('.studio-layout'); if(!layout)return;
  const sourceHtml=(s.sources||[]).map(x=>`<div class="source-card"><strong>${esc(x.title)}</strong><small>${esc(x.source||'Source')}</small><a href="${safeUrl(x.url)}" target="_blank" rel="noopener">Open source ↗</a></div>`).join('');
  const hasVideo=s.has_video,videoUrl=`/api/media/${id}/video`;
  const videoExt=(s.video_type||'video/mp4').includes('mp4')?'mp4':'webm';
  layout.innerHTML=`<div class="story-list">${app.stories.map(x=>`<button class="story-card ${x.id===id?'selected':''}" data-open="${x.id}"><span class="badge">${esc(x.status)}</span><strong>${esc(x.title)}</strong><small>${esc(x.format)}</small><span class="open-label">${x.id===id?'Currently open':'Open story →'}</span></button>`).join('')}<button class="smallbtn" id="addResearch">＋ Add a story from Discover</button></div><div class="panel editor"><div class="panel-head"><div><h2>Story workspace</h2><p>Niche: ${esc(app.settings.niche)} · Audience: ${esc(app.settings.audience)} · ${s.sources.length} research lead(s)</p></div><span class="badge">${esc(s.status)}</span></div><div class="editor-body"><label>WORKING TITLE<input id="editTitle" value="${esc(s.title)}"></label><div class="source-area"><div class="section-label">RESEARCH LEADS <span>${s.sources.length} attached</span></div>${sourceHtml||'<p class="muted">No sources attached. Find a story in Discover and attach its source before drafting.</p>'}</div><div class="section-label script-label">SCRIPT DRAFT <span>Editable · ${app.ai?'AI uses your niche and audience':'script provider needs setup'}</span></div><textarea id="scriptText" placeholder="Generate a script or paste a complete narration…">${esc(s.script)}</textarea><div class="editor-actions"><button class="secondary" id="saveScript">Save changes</button><button class="primary" id="makeDraft">✳ Generate complete spoken story</button></div><p class="muted">Reen needs the full spoken story, from its opening hook through its conclusion, before it can create narration or video. An outline is not enough.</p><section class="video-build"><div class="section-label">AI VIDEO PREVIEW <span>Gemini scenes + ElevenLabs narration</span></div><p class="muted">Reen creates live-action scenes from the story, joins them into an MP4, and adds your saved narration. Review each scene as it finishes, then preview the complete video.</p><label class="voice-label">AI VIDEO QUALITY<select id="videoQuality"><option value="360p">360p · lower cost</option><option value="720p">720p · HD</option></select></label><div class="video-actions"><button class="primary" id="generateVideo">▶ Generate AI video</button></div><div id="mediaStatus" class="muted">${s.has_voiceover?'Voiceover ready. Generate AI scenes to build the video.':'Write or generate the complete spoken story first. Reen will create narration and video from it.'}</div><div id="scenePreviews"></div>${s.has_voiceover?`<audio id="voicePreview" controls preload="metadata" src="/api/media/${id}/voiceover"></audio><button class="smallbtn" id="regenerateVoiceover">↻ Regenerate voiceover from spoken lines</button>`:''}${hasVideo?`<video id="videoPreview" controls playsinline preload="metadata" src="${esc(videoUrl)}"></video><div class="video-actions"><a class="smallbtn download-link" href="${esc(videoUrl)}" download="Reen-${esc(s.title.replace(/[^A-Za-z0-9]+/g,'-'))}.${videoExt}">⬇ Download ${videoExt.toUpperCase()}</a><select id="youtubePrivacy" aria-label="YouTube video visibility"><option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option></select><button class="primary" id="publishYoutube" ${app.youtube?.connected?'':'disabled'} title="${app.youtube?.connected?'Upload this video to your connected channel':'Connect YouTube in Settings to publish'}">↑ Publish to YouTube</button></div><p class="muted">${app.youtube?.connected?'Choose visibility, then publish to '+esc(app.youtube.channel.channel_title)+'.':'Connect a YouTube channel in Settings to enable publishing.'}</p>`:''}</section><div class="schedule-inline"><label>PLAN PUBLISH DATE<input type="datetime-local" id="publishDate" value="${esc(toLocalInput(s.publish_at))}"></label><button class="smallbtn" id="scheduleStory">Save to calendar</button></div></div></div>`;
  const videoHeading=$('.video-build .section-label');if(videoHeading){videoHeading.firstChild.textContent='VIDEO PREVIEW ';videoHeading.querySelector('span').textContent='Runway AI footage + ElevenLabs narration';$('.video-build>p.muted').textContent='Runway creates moving footage from each story beat. JSON2Video joins the clips with your narration into a finished MP4. Preview the scenes and final video before downloading or publishing.';$('#videoQuality').options[0].textContent='SD · 360p final video';$('#videoQuality').options[1].textContent='HD · 720p final video'}
  const cancelAllButton=document.createElement('button');cancelAllButton.type='button';cancelAllButton.className='secondary';cancelAllButton.textContent='■ Cancel all active video generations';cancelAllButton.onclick=cancelAllVideoJobs;$('.video-build .video-actions').append(cancelAllButton);
  const production=document.createElement('section');production.className='production-options';production.innerHTML=`<div class="section-label">CAST & VOICE STYLE <span>Used in narration and video scenes</span></div><div class="cast-options">${CAST_OPTIONS.map(c=>`<label><input type="checkbox" value="${esc(c)}" ${s.characters.includes(c)?'checked':''}><span>${esc(c)}</span></label>`).join('')}</div><label class="voice-label">VOICEOVER TYPE<select id="voiceStyle"><option value="documentary" ${s.voice_style==='documentary'?'selected':''}>Documentary · clear and steady</option><option value="warm" ${s.voice_style==='warm'?'selected':''}>Warm · conversational</option><option value="dramatic" ${s.voice_style==='dramatic'?'selected':''}>Dramatic · expressive</option></select></label><button class="smallbtn" id="saveProduction">Save cast & voice style</button>`;
  $('.video-build').before(production);
  layout.querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>openStory(+b.dataset.open));
  $('#addResearch').onclick=()=>setPage('Discover'); $('#saveScript').onclick=saveScript; $('#makeDraft').onclick=makeDraft; $('#scheduleStory').onclick=scheduleCurrent;
  $('#generateVideo').onclick=generateFullVideo;
  if($('#regenerateVoiceover'))$('#regenerateVoiceover').onclick=regenerateVoiceover;
  if($('#publishYoutube'))$('#publishYoutube').onclick=publishYoutubeVideo;
  $('#saveProduction').onclick=()=>saveProductionChoices(true);
  const pendingJob=localStorage.getItem(videoJobKey(id));
  if(pendingJob&&!hasVideo){$('#generateVideo').disabled=true;$('#mediaStatus').textContent='Resuming AI scene generation…';resumeVideoJob(id,pendingJob)}
}
function toLocalInput(v){if(!v)return '';const d=new Date(v);return isNaN(d)?'':new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)}
async function saveScript(notify=true){try{const s=await api('/api/stories/'+app.current.id,{method:'POST',body:JSON.stringify({title:$('#editTitle').value,script:$('#scriptText').value})});Object.assign(app.current,s.story);app.stories=app.stories.map(x=>x.id===s.story.id?s.story:x);if(notify)toast('Story saved');return true}catch(e){toast(e.message);return false}}
async function makeDraft(){try{if(!await saveScript(false))return;const b=$('#makeDraft');b.disabled=true;b.textContent='Writing…';const d=await api('/api/draft',{method:'POST',body:JSON.stringify({story:app.current})});$('#scriptText').value=d.script;app.current.script=d.script;app.current.status='In review';app.ai=d.ai_enabled;await refreshState(false);openStory(app.current.id);toast('Script generated. Review it and verify its sources.')}catch(e){toast(e.message);if($('#makeDraft')){$('#makeDraft').disabled=false;$('#makeDraft').textContent='✳ Generate story script'}}}
async function saveProductionChoices(notify=true){
  const id=app.current.id,characters=[...document.querySelectorAll('.cast-options input:checked')].map(x=>x.value),voice_style=$('#voiceStyle').value;
  try{const d=await api('/api/stories/'+id,{method:'POST',body:JSON.stringify({characters,voice_style})});Object.assign(app.current,d.story);app.stories=app.stories.map(x=>x.id===id?d.story:x);if(notify){await refreshState(false);openStory(id);toast('Cast and voice style saved')}return true}catch(e){toast(e.message);return false}
}
function videoNarration(text){
  const m=text.match(/VIDEO SCRIPT\s*[—-]\s*NARRATION ONLY\s*\n([\s\S]*?)\nEND NARRATION/i);
  const narration=m?m[1]:text;
  const speakerLabel=/^\s*(?:\*\*)?(?:narrator|voice[- ]?over|voiceover|host|speaker|storyteller|historian|investigator|local\s+witness|local\s+guide|story\s+subject)(?:\*\*)?(?:\s+(?:says|speaks|reads)\b\s*[:,—–-]?\s*|\s*[:,—–-]\s*)/i;
  const spoken=narration.split(/\r?\n/).map(line=>line.replace(/^\s*(?:[-*•]\s+|\d+[.)]\s+)/,'').replace(/^\s*#{1,6}\s*/,'').replace(speakerLabel,'').trim()).filter(Boolean).join('\n');
  if(!m&&text.trim().toUpperCase().startsWith('WORKING TITLE'))return '';
  return spoken;
}
const videoJobPolls = new Set();
const videoJobKey = id => `reen-video-job-${id}`;
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
async function cancelAllVideoJobs(){
  const button=$('#cancelVideoJobs');if(button)button.disabled=true;
  try{
    const result=await api('/api/video/cancel-all',{method:'POST',body:JSON.stringify({})});
    for(const id of result.story_ids||[])localStorage.removeItem(videoJobKey(id));
    if(result.cancelled){
      const extra=[result.gemini_cancel_failures?`Gemini cancellation could not be confirmed for ${result.gemini_cancel_failures} scene(s).`:'',result.provider_cancel_unavailable?`Some submitted provider jobs may still finish and use account credits.`:''].filter(Boolean).join(' ');
      if($('#mediaStatus'))$('#mediaStatus').textContent=`Cancelled ${result.cancelled} active video generation(s).${extra}`;
      $('#scenePreviews')?.replaceChildren();
      if($('#generateVideo')){$('#generateVideo').disabled=false;$('#generateVideo').textContent='▶ Generate AI video'}
      if($('#saveProduction'))$('#saveProduction').disabled=false;
    }else if($('#mediaStatus'))$('#mediaStatus').textContent='There are no active video generations to cancel.';
  }catch(error){if($('#mediaStatus'))$('#mediaStatus').textContent=error.message;toast(error.message)}
  finally{if($('#cancelVideoJobs'))$('#cancelVideoJobs').disabled=false}
}
function renderGeneratedScenes(job){
  const mount=$('#scenePreviews');if(!mount)return;
  for(const [index,src] of (job.scenes||[]).entries()){
    if(mount.querySelector(`[data-scene="${index+1}"]`))continue;
    const card=document.createElement('div');card.className='scene-preview';card.dataset.scene=String(index+1);
    const title=document.createElement('strong');title.textContent=`Scene ${index+1} ready`;
    const video=document.createElement('video');video.controls=true;video.playsInline=true;video.preload='metadata';video.src=src;
    card.append(title,video);mount.append(card);
  }
}
async function resumeVideoJob(storyId, jobId){
  if(videoJobPolls.has(jobId))return;
  videoJobPolls.add(jobId);
  const status=$('#mediaStatus');
  try{
    while(true){
      // Provider task APIs recommend polling at intervals of at least five seconds.
      await pause(5000);
      const job=await api(`/api/video/jobs/${encodeURIComponent(jobId)}`);
      renderGeneratedScenes(job);
      if(app.current?.id===storyId&&$('#mediaStatus')){
        if(job.status==='assembling')$('#mediaStatus').textContent='All scenes are ready. Combining them with your narration into an MP4…';
        else if(job.status==='complete')$('#mediaStatus').textContent='AI video is ready. Watch it before downloading or publishing.';
        else if(job.provider==='json2video')$('#mediaStatus').textContent='JSON2Video is assembling your video. The finished MP4 will appear here when ready.';
        else if(job.provider==='runway_json2video')$('#mediaStatus').textContent=job.status==='assembling'?'All Runway clips are ready. JSON2Video is combining them with your narration…':`Runway is generating moving footage… ${job.done||0} of ${job.total} scenes ready.`;
        else $('#mediaStatus').textContent=`Generating AI scenes… ${job.done} of ${job.total} complete (${job.resolution}).`;
      }
      if(job.status==='failed'||job.status==='cancelled'){
        localStorage.removeItem(videoJobKey(storyId));
        throw Error(job.status==='cancelled'?'Video generation was cancelled.':job.error||'AI video generation failed. You can start a new generation.');
      }
      if(job.status==='complete'){
        localStorage.removeItem(videoJobKey(storyId));
        await refreshState(false);
        if(app.current?.id===storyId){openStory(storyId);toast('AI video is ready. Preview, download, or publish it.');}
        break;
      }
    }
  }catch(error){
    if(app.current?.id===storyId&&$('#mediaStatus'))$('#mediaStatus').textContent=error.message;
    toast(error.message);
    if(localStorage.getItem(videoJobKey(storyId))&&error.status!==401&&error.status!==404)setTimeout(()=>resumeVideoJob(storyId,jobId),15000);
    else localStorage.removeItem(videoJobKey(storyId));
  }finally{
    videoJobPolls.delete(jobId);
    if(app.current?.id===storyId&&!localStorage.getItem(videoJobKey(storyId))){
      if($('#generateVideo')){$('#generateVideo').disabled=false;$('#generateVideo').textContent='▶ Generate AI video'}
      if($('#saveProduction'))$('#saveProduction').disabled=false;
    }
  }
}
async function regenerateVoiceover(){
  const id=app.current.id,button=$('#regenerateVoiceover');
  if(!await saveProductionChoices(false)||!await saveScript(false))return;
  if(button){button.disabled=true;button.textContent='Generating narration…'}
  try{
    await api('/api/voiceover',{method:'POST',body:JSON.stringify({id,voice_style:$('#voiceStyle')?.value||app.current.voice_style})});
    await refreshState(false);openStory(id);toast('Voiceover regenerated from spoken lines only.');
  }catch(error){toast(error.message);if($('#mediaStatus'))$('#mediaStatus').textContent=error.message}
  finally{if($('#regenerateVoiceover')){$('#regenerateVoiceover').disabled=false;$('#regenerateVoiceover').textContent='↻ Regenerate voiceover from spoken lines'}}
}
async function generateFullVideo(){
  const id=app.current.id,button=$('#generateVideo'),quality=$('#videoQuality')?.value||'360p';let status=$('#mediaStatus');
  button.disabled=true;$('#saveProduction').disabled=true;
  try{
    status.textContent='Saving the story, cast, and voice settings…';
    if(!await saveProductionChoices(false)||!await saveScript(false))return;
    const spokenStory=videoNarration($('#scriptText').value);
    if(!spokenStory.trim())throw Error('Generate or write the complete spoken story in the script editor before generating video.');
    if(!app.current.has_voiceover){
      status.textContent='Generating the ElevenLabs narration…';
      await api('/api/voiceover',{method:'POST',body:JSON.stringify({id,voice_style:$('#voiceStyle').value})});
      await refreshState(false);openStory(id);
      status=$('#mediaStatus');if($('#generateVideo'))$('#generateVideo').disabled=true;
    }
    status.textContent='Starting or resuming Runway footage generation…';
    const job=await api('/api/video/start',{method:'POST',body:JSON.stringify({id,resolution:quality})});
    localStorage.setItem(videoJobKey(id),job.id);
    status.textContent=job.provider==='runway_json2video'?'Runway is generating moving story footage. You can leave this tab open while Reen works.':job.provider==='json2video'?'JSON2Video is assembling your video. You can leave this tab open while Reen works.':`${job.resumed?'Resuming':'Generating'} AI scenes… ${job.done||0} of ${job.total} complete (${job.resolution}). You can leave this tab open while Reen works.`;
    resumeVideoJob(id,job.id);
  }catch(error){status.textContent=error.message;toast(error.message)}
  finally{const running=Boolean(localStorage.getItem(videoJobKey(id)));if($('#generateVideo'))$('#generateVideo').disabled=running;if($('#generateVideo')&&running)$('#generateVideo').textContent='Generating…';if($('#saveProduction'))$('#saveProduction').disabled=running}
}
async function publishYoutubeVideo(){
  const id=app.current.id,button=$('#publishYoutube'),status=$('#mediaStatus');
  if(!app.youtube?.connected){toast('Connect a YouTube channel in Settings first.');return}
  button.disabled=true;status.textContent='Preparing your video for YouTube…';
  try{
    const response=await fetch(`/api/media/${id}/video`);if(!response.ok)throw Error('Could not load the saved video. Please try again.');const blob=await response.blob();
    if(!blob.size)throw Error('The video file is empty. Generate the video again.');
    const mime=blob.type.includes('mp4')?'video/mp4':'video/webm';
    const title=$('#editTitle').value.trim()||app.current.title;
    const session=await api('/api/youtube/upload/start',{method:'POST',body:JSON.stringify({id,mime_type:mime,size:blob.size,title,privacy:$('#youtubePrivacy')?.value||'private'})});
    const chunkSize=4*1024*1024;let offset=0,result;
    while(offset<blob.size){
      const end=Math.min(offset+chunkSize,blob.size),chunk=blob.slice(offset,end);
      const response=await fetch('/api/youtube/upload/chunk',{method:'POST',headers:{'Content-Type':mime,'Content-Range':`bytes ${offset}-${end-1}/${blob.size}`,'X-YouTube-Upload-Url':session.upload_url},body:chunk});
      const data=await response.json().catch(()=>({error:'YouTube returned an unreadable upload response.'}));
      if(!response.ok)throw Error(data.error||`YouTube upload failed (${response.status}).`);
      if(data.done){result=data;offset=blob.size;break}
      if(!Number.isInteger(data.next_offset)||data.next_offset<=offset||data.next_offset>blob.size)throw Error('YouTube did not confirm upload progress. Please retry.');
      offset=data.next_offset;status.textContent=`Uploading to YouTube… ${Math.floor(offset/blob.size*100)}%`;
    }
    if(!result?.video_url)throw Error('YouTube did not confirm that the video was published.');
    status.innerHTML=`Published to <a href="${esc(result.video_url)}" target="_blank" rel="noopener">YouTube ↗</a>`;button.textContent='✓ Published';toast('Video uploaded to YouTube');
  }catch(error){status.textContent=error.message;toast(error.message);button.disabled=false}
}
async function scheduleCurrent(){try{const d=$('#publishDate').value;if(!d)throw Error('Choose a publish date and time.');const when=new Date(d).toISOString();const r=await api('/api/schedule',{method:'POST',body:JSON.stringify({id:app.current.id,publish_at:when})});Object.assign(app.current,r.story);await refreshState(false);toast(r.message);openStory(app.current.id)}catch(e){toast(e.message)}}
function renderSchedule(){basePage('Publishing plan','Schedule','Plan a cadence that works for your channel. Dates are saved locally; YouTube uploads are not connected yet.','<button class="primary" id="scheduleNew">＋ Add a story</button>');$('#pageBody').innerHTML=`<div class="panel"><div class="panel-head"><div><h2>Upcoming videos</h2><p>All times are shown in your device time zone.</p></div></div>${app.stories.filter(s=>s.status==='Scheduled').length?app.stories.filter(s=>s.status==='Scheduled').map(s=>`<div class="result"><div><h3>${esc(s.title)}</h3><p>${new Date(s.publish_at).toLocaleString()}</p></div><button class="smallbtn" data-open="${s.id}">Edit story</button></div>`).join(''):'<div class="empty">Nothing scheduled yet. Open a story in Story studio and choose a publish date.</div>'}</div><div class="notice">Planning only: Reen saves the date but does not upload to YouTube or run in the background yet.</div>`;$('#scheduleNew').onclick=()=>openModal();$('#pageBody').querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>openStory(+b.dataset.open));}
function renderSettings(){basePage('Workspace','Settings','Manage your workspace profile and creator preferences.');$('#pageBody').innerHTML=`<div class="panel settings-panel"><div class="panel-head"><div><h2>Account & workspace</h2><p>Your creator workspace details.</p></div></div><div class="settings-account"><div><strong>${esc(app.me?.workspace||'My workspace')}</strong><small>${esc(app.me?.email||'')} · ${esc(app.me?.role||'owner')}</small></div><span class="badge">Private workspace</span></div><div class="panel-head"><div><h2>YouTube channel</h2><p>Authorize this account to prepare your channel for publishing.</p></div></div><div class="settings-account"><div><strong id="youtubeChannelName">${app.youtube?.connected?esc(app.youtube.channel.channel_title):'No channel connected'}</strong><small id="youtubeChannelId">${app.youtube?.connected?'Channel ID: '+esc(app.youtube.channel.channel_id):'Only this Reen account can access its channel connection.'}</small></div>${app.youtube?.connected?'<button class="secondary" id="disconnectYoutube">Disconnect</button>':'<button class="primary" id="connectYoutubeSettings">Connect YouTube</button>'}</div><div class="panel-head"><div><h2>Research profile</h2><p>Used to find and frame story leads for your channel.</p></div></div><form id="settingsForm" class="settings-form"><label>NICHE<input name="niche" value="${esc(app.settings.niche)}" required placeholder="e.g. West African food history"></label><label>WHO IS THIS FOR?<input name="audience" value="${esc(app.settings.audience)}"></label><label>REGION<input name="region" value="${esc(app.settings.region)}" maxlength="2" placeholder="US"></label><label>LANGUAGE<input name="language" value="${esc(app.settings.language)}"></label><label>DEFAULT PUBLISHING CADENCE<input name="schedule" value="${esc(app.settings.schedule)}"></label><button class="primary">Save settings</button></form></div><div class="notice">Channel authorization uses Google OAuth and is stored encrypted for this account. It does not publish videos or run scheduled uploads yet.</div>`;$('#settingsForm').onsubmit=saveSettings;if($('#connectYoutubeSettings'))$('#connectYoutubeSettings').onclick=connectYoutube;if($('#disconnectYoutube'))$('#disconnectYoutube').onclick=disconnectYoutube;}
function renderPremium(){basePage('Plans','Premium plan','See what Reen is building for creators and teams.');$('#pageBody').innerHTML=`<div class="notice" style="margin:0 0 16px;max-width:none">Billing is not connected yet. Your workspace stays on the free plan; no upgrade or charge can be made here.</div><div class="plan-grid"><article class="plan-card current"><span class="plan-state">CURRENT PLAN</span><h3>Free</h3><p>Explore Reen’s creator workflow.</p><ul><li>Niche discovery</li><li>Story research and script workspace</li><li>Video preview workflow</li></ul><button class="secondary" disabled>Active plan</button></article><article class="plan-card coming-soon"><span class="plan-state">COMING SOON</span><h3>Creator</h3><p>More room to publish and refine your channel.</p><ul><li>Higher generation limits</li><li>More connected channels</li><li>Publishing automation</li></ul><button class="secondary" disabled>Upgrade unavailable</button></article><article class="plan-card coming-soon"><span class="plan-state">COMING SOON</span><h3>Studio</h3><p>Shared production for creator teams.</p><ul><li>Team seats and roles</li><li>Shared workspaces</li><li>Production collaboration</li></ul><button class="secondary" disabled>Upgrade unavailable</button></article></div>`;}
async function saveSettings(e){e.preventDefault();const body=Object.fromEntries(new FormData(e.currentTarget));try{const d=await api('/api/settings',{method:'POST',body:JSON.stringify(body)});app.settings=d.settings;toast('Niche settings saved');setPage('Discover')}catch(err){toast(err.message)}}
function renderAnalytics(){basePage('Channel insights','Analytics','Connect a channel to prepare Reen for YouTube publishing.');$('#pageBody').innerHTML=`<div class="panel empty">${app.youtube?.connected?'Connected channel: '+esc(app.youtube.channel.channel_title)+'. Channel analytics are not implemented yet.':'Connect a YouTube channel in Settings to authorize Reen.'}</div>`;}
function openModal(title='Start a new story',desc='Add a topic to save it to your local story workspace.'){ $('#modalTitle').textContent=title;$('#modalDesc').textContent=desc;$('#modal').classList.add('open');setTimeout(()=>$('#topic').focus(),50)}
async function createStory(){const title=$('#topic').value.trim();if(!title){$('#topic').focus();toast('Add a story idea to continue');return}try{const d=await api('/api/stories',{method:'POST',body:JSON.stringify({title,format:$('#format').value})});app.stories.unshift(d.story);$('#modal').classList.remove('open');$('#topic').value='';toast('Story saved to your workspace');openStory(d.story.id)}catch(e){toast(e.message)}}
async function refreshState(goOverview=true){const d=await api('/api/state');app.settings=d.settings;app.stories=d.stories;app.ai=d.ai_enabled;app.me=d.me;app.youtube=await api('/api/youtube/status').catch(()=>({connected:false,channel:null}));app.onboardingComplete=true;showAuthenticated(d.me);if(app.page==='Onboarding')app.page='Overview';if(goOverview){setPage(app.page);if(app.page==='Story studio'){try{const id=Number(sessionStorage.getItem('reen-current-story'));if(id)openStory(id)}catch{}}}}
document.querySelectorAll('.bottom-nav [data-page]').forEach(b=>b.onclick=()=>setPage(b.dataset.page));
document.querySelectorAll('[data-goto]').forEach(b=>b.onclick=()=>setPage(b.dataset.goto));
$('#newStory').onclick=()=>openModal();$('#create').onclick=createStory;$('#close').onclick=$('#cancel').onclick=()=>$('#modal').classList.remove('open');$('#modal').onclick=e=>{if(e.target.id==='modal')$('#modal').classList.remove('open')};
function connectYoutube(){window.location.href='/api/youtube/connect'}
async function disconnectYoutube(){if(!confirm('Disconnect this YouTube channel from Reen?'))return;try{await api('/api/youtube/disconnect',{method:'POST',body:'{}'});app.youtube={connected:false,channel:null};toast('YouTube channel disconnected');renderSettings()}catch(e){toast(e.message)}}
$('#connect').onclick=$('#connectTop').onclick=connectYoutube;$('#bell').onclick=()=>toast('You’re all caught up');
$('#moreMenu').onclick=e=>{e.stopPropagation();const menu=$('#moreDropdown'),open=!menu.classList.contains('open');menu.classList.toggle('open',open);$('#moreMenu').setAttribute('aria-expanded',String(open))};
document.addEventListener('click',e=>{if(!e.target.closest('.more-holder')){$('#moreDropdown').classList.remove('open');$('#moreMenu').setAttribute('aria-expanded','false')}});
async function signOut(){try{await api('/api/logout',{method:'POST',body:'{}'})}finally{showAuth('login')}}
$('#logout').onclick=$('#logoutTop').onclick=$('#menuSignout').onclick=signOut;
// Add styles for the research, settings and writing workspaces.
const styles=document.createElement('style');styles.textContent=`.results{padding:0 20px}.result{display:grid;grid-template-columns:30px minmax(0,1fr) auto;gap:13px;align-items:start;padding:17px 0;border-bottom:1px solid #eff2ef}.result:last-child{border:0}.result-num{font:600 11px Manrope;color:#a0aaa3;padding-top:3px}.result h3{font:600 13px Manrope;margin:0 0 6px}.result p{font-size:11px;color:#758078;line-height:1.55;margin:0 0 7px}.result a,.source-card a{font-size:10px;color:#286d52;font-weight:600}.empty{padding:30px 20px;text-align:center;color:#7e8983;font-size:12px;line-height:1.6}.error{color:#a35641}.studio-layout{display:grid;grid-template-columns:minmax(190px,.65fr) minmax(0,1.8fr);gap:15px;align-items:start}.story-list{display:grid;gap:8px}.story-card{background:#fff;border:1px solid #e9edea;border-radius:10px;padding:13px;text-align:left;display:grid;gap:8px;box-shadow:var(--shadow)}.story-card.selected{border-color:#78a088;box-shadow:0 0 0 2px #e4eee6}.story-card strong{font:600 12px Manrope;line-height:1.5}.story-card small{font-size:10px;color:#87928b}.open-label{font-size:10px;color:#286d52;font-weight:600}.editor-body{padding:17px 19px}.editor-body label,.settings-form label{display:grid;gap:7px;font-size:9px;font-weight:700;letter-spacing:.5px;color:#728078}.editor-body input,.settings-form input{border:1px solid #e2e8e3;border-radius:7px;padding:10px;font:500 12px 'DM Sans';color:#25332b}.section-label{font-size:9px;letter-spacing:.6px;color:#748078;font-weight:700;display:flex;justify-content:space-between;margin:19px 0 9px}.section-label span{font-weight:500}.source-area{display:grid;gap:7px}.source-card{border:1px solid #edf0ed;background:#fafbfa;border-radius:8px;padding:10px;display:grid;gap:5px}.source-card strong{font-size:10px}.source-card small,.muted{font-size:10px;color:#89948c}.script-label{margin-top:20px}.editor-body textarea{width:100%;min-height:300px;border:1px solid #e2e8e3;border-radius:8px;padding:12px;resize:vertical;font:12px/1.7 'DM Sans';color:#26342d}.editor-actions{display:flex;justify-content:flex-end;gap:8px;margin-top:10px}.editor-actions button:disabled{opacity:.55}.schedule-inline{display:flex;align-items:end;justify-content:space-between;gap:10px;border-top:1px solid #edf0ed;margin-top:18px;padding-top:14px}.schedule-inline label{flex:1}.settings-panel{max-width:680px}.settings-form{padding:20px;display:grid;grid-template-columns:1fr 1fr;gap:17px}.settings-form label:first-child,.settings-form label:last-of-type{grid-column:1/-1}.settings-form button{justify-self:start}.notice{max-width:680px;background:#f0f4ec;color:#65735f;border-radius:9px;padding:13px 15px;margin-top:14px;font-size:10px;line-height:1.6}.result .smallbtn{margin:0}.page-title{font-family:Manrope}.content[data-dashboard="true"]{}@media(max-width:760px){.studio-layout{grid-template-columns:1fr}.story-list{grid-template-columns:repeat(2,minmax(0,1fr))}.result{grid-template-columns:24px minmax(0,1fr)}.result>.smallbtn{grid-column:2;justify-self:start}.settings-form{grid-template-columns:1fr}.settings-form label:first-child,.settings-form label:last-of-type{grid-column:auto}.schedule-inline{align-items:stretch;flex-direction:column}}`;
document.head.appendChild(styles);
const videoStyles=document.createElement('style');videoStyles.textContent='.video-build{margin-top:22px;padding:15px;border:1px solid #e7ece8;background:#fafbf9;border-radius:10px}.video-build .section-label{margin:0 0 7px}.video-build .muted{line-height:1.6}.video-actions{display:flex;gap:9px;margin:13px 0}.video-build audio,.video-build video{display:block;width:100%;margin-top:12px;border-radius:8px}.video-build video{background:#12231c;max-height:65vh}.video-build #mediaStatus{min-height:16px}.scene-preview{margin-top:14px;padding:12px;border:1px solid #e7ece8;background:#fff;border-radius:9px}.scene-preview strong{font-size:11px;color:#286d52}.video-actions button:disabled,.niche-picker button:disabled{opacity:.5;cursor:not-allowed}.niche-grid{padding:0 18px 18px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.niche-option{border:1px solid #e7ede8;background:#fff;border-radius:9px;padding:12px;text-align:left;display:grid;gap:6px}.niche-option:hover,.niche-option.chosen{border-color:#70a081;background:#f5f8f2}.niche-option strong{font:700 12px Manrope}.niche-option span{font-size:10px;line-height:1.45;color:#78847c}.niche-option small{font-size:9px;color:#286d52;font-weight:700}.cast-options{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px;margin:10px 0 14px}.cast-options label{display:flex;align-items:center;gap:7px;background:#fff;border:1px solid #e7ece8;padding:9px;border-radius:8px;font-size:10px;color:#57665d}.cast-options input{accent-color:#286d52}.voice-label{display:grid;gap:6px;font-size:9px;font-weight:700;color:#728078;margin:10px 0}.voice-label select{border:1px solid #e2e8e3;border-radius:7px;padding:10px;background:#fff}.download-link{display:inline-flex;align-items:center;text-decoration:none;background:#fff;border:1px solid #dbe5d4;color:#286d52;padding:8px 10px;border-radius:7px;font-size:10px;font-weight:600}@media(max-width:760px){.video-actions{flex-direction:column}.video-actions button{width:100%}.niche-grid{grid-template-columns:1fr}.cast-options{grid-template-columns:repeat(2,minmax(0,1fr))}}';document.head.appendChild(videoStyles);
const paginationStyle=document.createElement('style');paginationStyle.textContent='.pagination{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px 0;color:#77837b;font-size:10px}.pagination button:disabled{opacity:.45;cursor:not-allowed}@media(max-width:520px){.pagination{flex-wrap:wrap}.pagination span{order:-1;width:100%;text-align:center}}';document.head.appendChild(paginationStyle);
const nichePagingStyle=document.createElement('style');nichePagingStyle.textContent='.niche-grid{grid-template-columns:repeat(3,minmax(0,1fr))}.niche-more-wrap{display:flex;justify-content:center;padding:0 18px 18px}.niche-more-wrap button{font-size:10px}@media(max-width:900px){.niche-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:760px){.niche-grid{grid-template-columns:1fr}}';document.head.appendChild(nichePagingStyle);
const onboardingStyle=document.createElement('style');onboardingStyle.textContent='body:not(.authenticated) .bottom-nav,body.onboarding .bottom-nav{display:none}.custom-niche-form{border-top:1px solid #edf0ed;padding:18px}.custom-niche-form>label{display:block;font-size:9px;font-weight:700;color:#77837b;margin-bottom:8px}.custom-niche-form>div{display:flex;gap:8px}.custom-niche-form input{flex:1;min-width:0;border:1px solid #e2e8e3;border-radius:8px;padding:10px;font-size:12px}.custom-niche-form .primary{font-size:10px}@media(max-width:560px){.custom-niche-form>div{flex-direction:column}.custom-niche-form .primary{width:100%}}';document.head.appendChild(onboardingStyle);
const googleAuthErrors={google_not_configured:'Google sign-in is not configured yet. Add the Google OAuth credentials in Vercel and redeploy.',google_cancelled:'Google sign-in was cancelled.',google_state:'Google sign-in could not be verified. Please try again.',google_email:'Google did not provide a verified email for this account.',google_account_conflict:'An account already exists with this email. Sign in with your email and password first.',google_failed:'Google sign-in failed. Please try again.'};
const authParams=new URLSearchParams(location.search),googleAuthError=authParams.get('auth_error'),youtubeError=authParams.get('youtube_error'),youtubeConnected=authParams.get('youtube_connected');
if(googleAuthError||youtubeError||youtubeConnected)history.replaceState({},'',location.pathname);
refreshState().then(()=>{if(youtubeConnected)toast('YouTube channel connected');if(youtubeError)toast(({not_configured:'YouTube OAuth is not configured yet. Check Vercel environment variables.',cancelled:'YouTube connection was cancelled.',state:'YouTube authorization could not be verified. Try again.',connect_failed:'Could not connect YouTube. Check API setup and server logs.'})[youtubeError]||'YouTube connection failed.')}).catch(e=>{if(e.status===401)showAuth('login',googleAuthErrors[googleAuthError]||'');else{showAuth('login','Reen could not connect to its service. Please try again shortly.')}});
