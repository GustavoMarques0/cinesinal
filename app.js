"use strict";
const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const keys = {prefs:"cinesinal.preferences.v2", history:"cinesinal.history.v1", feedback:"cinesinal.feedback.v1",
  seen:"cinesinal.seen.v1", library:"cinesinal.library.v1", remember:"cinesinal.remember.v1", hide:"cinesinal.hideWatched.v1"};
function read(key, fallback) { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } }
function write(key, value) { localStorage.setItem(key, JSON.stringify(value)); }
const escapeHTML = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
const norm = value => String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
const number = value => Number(value || 0).toLocaleString("pt-BR");
const sampleIds = {1:329865,2:157336,3:496243,4:194,5:545611,6:244786,7:100088,8:95396,9:70523,10:136315,11:693134,12:310569};
function tmdbId(f) { return String(f.id).startsWith("tmdb-") ? String(f.id).slice(5) : sampleIds[f.id]; }
function key(f) { return f.tipo + "|" + (tmdbId(f) ? "tmdb-" + tmdbId(f) : f.id); }
const titles = new Map();
function index(f) { const k=key(f); titles.set(k,f); return k; }
function unique(items) {
  const ids=new Set(), names=new Set();
  return items.filter(f => {
    const id=key(f), name=[f.tipo,norm(f.titulo).trim(),f.ano].join("|");
    if(ids.has(id)||names.has(name)) return false;
    ids.add(id); names.add(name); return true;
  });
}
const genres=["Ação","Aventura","Animação","Comédia","Crime","Documentário","Drama","Família","Fantasia","Ficção científica","História","Mistério","Música","Romance","Suspense","Terror"];
const countries={BR:"Brasil",DE:"Alemanha",AR:"Argentina",AU:"Austrália",CA:"Canadá",CN:"China",KR:"Coreia do Sul",ES:"Espanha",US:"Estados Unidos",FR:"França",IN:"Índia",IT:"Itália",JP:"Japão",MX:"México",GB:"Reino Unido"};
const library=read(keys.library,{}), feedback=read(keys.feedback,[]);
Object.values(library).forEach(entry=>{if(entry.item) index(entry.item)});
let catalog=[], trends=[], list=[], homeExtras=[], source="", trendSource="", shelf="saved", view="", catalogReady=false, spotlightItem=null;
let query=null, resolved={}, canPage=false, pageNumber=21, revision=0, busy=false, message="", toastTimer;
function toast(text) { $("#toast").textContent=text; clearTimeout(toastTimer); toastTimer=setTimeout(()=>$("#toast").textContent="",2500); }
function isAnimation(f){return (f.generos||[]).some(g=>["animacao","anime"].includes(norm(g)));}
function byPopularity(a,b){return (b.popularidade||0)-(a.popularidade||0)||(b.votos||0)-(a.votos||0);}
function balancedScore(f,maxVotes){
  const year=Number(f.ano)||0, rating=Math.max(0,Math.min(10,Number(f.avaliacao)||0))/10;
  const confidence=Math.log1p(Math.max(0,Number(f.votos)||0))/Math.log1p(Math.max(1,maxVotes));
  const trustedRating=rating*(.65+.35*confidence);
  const recent=year?Math.max(0,Math.min(1,(year-(new Date().getFullYear()-25))/25)):0;
  return .56*trustedRating+.29*recent+.15*confidence;
}
function spotlightBackground(movie){
  const asset=String(movie?.backdrop||movie?.poster||"");
  if(!/^https:\/\/image\.tmdb\.org\//.test(asset))return "";
  return "linear-gradient(90deg,#121014 4%,#151217f5 32%,#141116a8 54%,#14111612 84%),linear-gradient(0deg,#100e11 0%,transparent 28%),url(\""+asset+"\")";
}
function syncSpotlight(){
  const searching=Boolean(query||$("#description").value.trim());
  $("#spotlight").hidden=searching||!spotlightItem;
  $(".cover").style.backgroundImage=searching?"":spotlightBackground(spotlightItem);
}
function renderSpotlight(items,live=false){
  const candidates=(items||[]).filter(f=>f.tipo==="Filme");
  const movie=[...candidates].sort((a,b)=>byPopularity(a,b)||Number(b.avaliacao||0)-Number(a.avaliacao||0))[0];
  const button=$("#spotlight");spotlightItem=movie||null;
  if(!movie){button.hidden=true;return;}
  index(movie);button.hidden=false;
  button.querySelector("small").textContent=live?"FILME EM ALTA AGORA":"FILME POPULAR NO CATÁLOGO";
  button.querySelector("strong").innerHTML=escapeHTML(movie.titulo)+' <span aria-hidden="true">↗</span>';
  button.lastElementChild.textContent=[movie.ano,movie.avaliacao?"★ "+number(movie.avaliacao):"",movie.votos?number(movie.votos)+" avaliações":""].filter(Boolean).join(" · ");
  button.setAttribute("aria-label",movie.titulo+", filme "+(live?"em alta agora":"popular no catálogo")+", abrir ficha");
  syncSpotlight();
}
function voteOf(f) {return feedback.find(v=>(String(v.id)===String(f.id)&&(!v.tipo||v.tipo===f.tipo))||v.chave===key(f));}
function voteButtons(f) {
  const current=voteOf(f)?.voto;
  return '<div class="votes">'+[["like","Gostei"],["dislike","Não gostei"]].map(([v,label])=>
    '<button class="vote" type="button" data-vote="'+v+'" aria-pressed="'+(current===v)+'">'+label+'</button>').join("")+'</div>';
}
function image(f) {
  const url=String(f.poster||"");
  return /^https:\/\//.test(url)?'<img src="'+escapeHTML(url)+'" alt="" loading="lazy" decoding="async">':"";
}
document.addEventListener("error",event=>{if(event.target instanceof HTMLImageElement)event.target.hidden=true;},true);
function card(f) {
  const k=escapeHTML(index(f)), title=escapeHTML(f.titulo), saved=Boolean(library[key(f)]?.saved);
  const requested=resolved?.generos||query?.generos||[], allGenres=f.generos||[];
  const selected=requested.map(g=>allGenres.find(actual=>norm(actual)===norm(g)||
    (norm(g)==="acao"&&norm(actual)==="acao e aventura")||(norm(g)==="aventura"&&norm(actual)==="acao e aventura"))).filter(Boolean);
  const shownGenres=[...new Set([...selected,...allGenres])].slice(0,3);
  return '<article class="card" data-key="'+k+'"><div class="art" data-initial="'+escapeHTML(f.titulo?.[0])+'"><button class="cover-btn" data-open aria-label="Abrir ficha de '+title+'">'+image(f)+'</button>'+
    '<button class="save" data-save aria-pressed="'+saved+'" aria-label="'+(saved?'Remover da lista':'Salvar para assistir')+' · '+title+'">'+(saved?'✓':'+')+'</button>'+
    (f.avaliacao?'<span class="rate">★ '+number(f.avaliacao)+'</span>':'')+'</div><h4><button class="plain-title" data-open>'+title+'</button></h4><div class="meta">'+
    escapeHTML([f.ano,shownGenres.join(" · "),library[key(f)]?.watched?'Já assisti':''].filter(Boolean).join(" · "))+'</div>'+
    (f.votos?'<div class="audience-proof">'+number(f.votos)+' avaliações do público</div>':'')+
    '<p class="synopsis">'+escapeHTML(f.sinopse)+'</p>'+voteButtons(f)+'</article>';
}
function syncRail(track) {
  const buttons=track.parentElement.querySelectorAll("[data-dir]");
  buttons[0].disabled=track.scrollLeft<=2;
  buttons[1].disabled=track.scrollLeft+track.clientWidth>=track.scrollWidth-2;
}
function rails(container, items, empty) {
  const groups=[["Filmes",items.filter(f=>f.tipo==="Filme"&&!isAnimation(f))],["Séries",items.filter(f=>f.tipo==="Série"&&!isAnimation(f))],["Animações",items.filter(isAnimation)]];
  renderGroups(container,groups,empty);
}
function renderGroups(container,groups,empty) {
  const old=new Map([...container.querySelectorAll(".track")].map(t=>[t.dataset.group,t.scrollLeft]));
  container.innerHTML=groups.filter(([,items])=>items.length).map(([name,items])=>{const label=escapeHTML(name);return (
    '<section class="rail"><div class="rail-head"><h3>'+label+' <small>'+items.length+'</small></h3><div class="arrows"><button data-dir="-1" aria-label="Voltar em '+label+'">‹</button><button data-dir="1" aria-label="Avançar em '+label+'">›</button></div></div>'+
    '<div class="track" tabindex="0" role="region" aria-label="'+label+'" data-group="'+label+'">'+items.map(card).join("")+'</div></section>');}).join("")||'<p class="empty">'+escapeHTML(empty)+'</p>';
  container.querySelectorAll(".track").forEach(t=>{t.scrollLeft=old.get(t.dataset.group)||0;syncRail(t);t.addEventListener("scroll",()=>syncRail(t),{passive:true});});
}
function homeSelection(items) {
  const counts=[0,0,0];
  return [...items].sort(byPopularity).filter(f=>++counts[isAnimation(f)?2:f.tipo==="Série"?1:0]<=24);
}
function renderResults() {
  const personal=$("#personal");
  let related=[];
  const liked=!query && [...feedback].reverse().find(v=>v.voto==="like" && (titles.has(v.chave)||catalog.some(f=>String(f.id)===String(v.id))));
  if(liked){
    const seed=titles.get(liked.chave)||catalog.find(f=>String(f.id)===String(liked.id));
    related=similar(seed).filter(f=>!library[key(f)]?.watched&&!voteOf(f));
    renderGroups(personal,[["Porque você gostou de "+seed.titulo,related]],"");
  }else personal.replaceChildren();
  personal.hidden=!related.length;
  const reserved=new Set(related.map(key));
  let items=query?[...list]:unique([...homeSelection(catalog.filter(f=>!reserved.has(key(f))&&voteOf(f)?.voto!=="dislike")),...homeExtras]).filter(f=>!reserved.has(key(f))&&voteOf(f)?.voto!=="dislike");
  if($("#hide-watched").checked) items=items.filter(f=>!library[key(f)]?.watched);
  const order=$("#order").value;
  if(order==="rating")items.sort((a,b)=>b.avaliacao-a.avaliacao||b.votos-a.votos);
  if(order==="recent")items.sort((a,b)=>(b.ano||0)-(a.ano||0));
  if(order==="trending")items.sort((a,b)=>byPopularity(a,b)||Number(b.avaliacao||0)-Number(a.avaliacao||0));
  if(order==="balanced"){
    const maxVotes=Math.max(1,...items.map(f=>Number(f.votos)||0));
    items.sort((a,b)=>balancedScore(b,maxVotes)-balancedScore(a,maxVotes)||(b.votos||0)-(a.votos||0)||(b.ano||0)-(a.ano||0));
  }
  $("#results-label").textContent=query?"SUA BUSCA":"EXPLORAR O CATÁLOGO";
  syncSpotlight();
  $("#results-title").textContent=query?"Sugestões para você":"Na sua próxima sessão";
  const failed=!busy&&!items.length&&Boolean(message);
  $("#results-note").textContent=failed?"":message||(items.length?items.length+related.length+" títulos":"");
  rails($("#results"),items,busy?"Procurando títulos…":(failed?message:(items.length===0&&$("#hide-watched").checked?"Nenhum título para mostrar. Você pode incluir os já assistidos.":"Nenhum título encontrado neste recorte.")));
  const empty=$("#results .empty");
  if(failed&&empty){empty.classList.add("error");empty.setAttribute("role","alert");}
  $("#more").hidden=!catalogReady||!canPage||pageNumber>500||busy;
  $("#reset-search").hidden=!query&&!$("#description").value&&!hasFilter(prefs());
}
function renderRadar() {
  $("#trend-source").textContent=trendSource.startsWith("TMDB")?"Tendências de hoje no TMDB.":"Ordenado pela popularidade disponível no catálogo.";
  rails($("#trends"),trends,"Ainda não há títulos em alta disponíveis.");
  const rated=catalog.filter(f=>f.avaliacao>0);
  const total=catalog.reduce((a,f)=>a+(f.votos||0),0);
  const sums={};
  for(const f of catalog)for(const g of f.generos||[]) sums[g]=(sums[g]||0)+(f.votos||0);
  const top=Object.entries(sums).filter(([,n])=>n>0).sort((a,b)=>b[1]-a[1]).slice(0,6);
  $("#metrics").innerHTML=[["Títulos carregados",number(catalog.length)],["Nota média",rated.length?number(+(rated.reduce((a,f)=>a+f.avaliacao,0)/rated.length).toFixed(1)):"—"],["Votos no recorte",number(total)],["Gênero mais votado",top[0]?.[0]||"—"]].map(([k,v])=>'<div class="metric"><span>'+k+'</span><strong>'+escapeHTML(v)+'</strong></div>').join("");
  $("#bars").innerHTML=top.map(([g,n])=>'<div class="bar"><span>'+escapeHTML(g)+'</span><i style="width:'+Math.round(100*n/top[0][1])+'%"></i><small>'+number(n)+'</small></div>').join("")||"Sem volume de votos disponível.";
}
function renderLibrary() {
  const entries=Object.values(library).filter(entry=>entry[shelf]).sort((a,b)=>b[shelf]-a[shelf]);
  $("#nav-count").textContent=Object.values(library).filter(e=>e.saved).length;
  $$("[data-shelf]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.shelf===shelf)));
  $("#library-note").textContent=entries.length+" "+(entries.length===1?"título":"títulos")+" neste navegador";
  $("#library").className=entries.length?"library-grid":"";
  $("#library").innerHTML=entries.map(e=>card(titles.get(key(e.item))||e.item)).join("")||'<p class="empty">'+(shelf==="saved"?"Use o + em um pôster para guardar o título aqui.":'Abra a ficha de um título e selecione “Já assisti”.')+'</p>';
}
function navigate() {
  view=["radar","lista"].includes(location.hash.slice(1))?location.hash.slice(1):"descobrir";
  $$(".view").forEach(s=>s.hidden=s.id!==view);
  $$("nav a").forEach(a=>{if(a.hash==="#"+view)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");});
  if(view==="radar")renderRadar();else if(view==="lista")renderLibrary();else renderResults();
  window.scrollTo(0,0);
}
function refresh() {
  $("#nav-count").textContent=Object.values(library).filter(e=>e.saved).length;
  if(view==="lista")renderLibrary();else if(view==="radar")renderRadar();else renderResults();
}
function prefs(){return {texto:$("#description").value.trim(),tipo:$("#type").value,ano:$("#year").value,pais:$("#country").value,
  generos:$$("[data-genre][aria-pressed=true]").map(b=>b.dataset.genre)};}
function hasFilter(p){return p.generos.length||p.tipo!=="Todos"||p.ano!=="Qualquer"||p.pais;}
function applyPrefs(p={}) {
  $("#description").value=p.texto||"";$("#type").value=p.tipo||"Todos";$("#year").value=p.ano||"Qualquer";
  if($("#year").selectedIndex<0)$("#year").selectedIndex=0;
  if(p.pais&&!Array.from($("#country").options).some(o=>o.value===p.pais))$("#country").add(new Option(countries[p.pais]||p.pais,p.pais));
  $("#country").value=p.pais||"";
  $$("[data-genre]").forEach(b=>b.setAttribute("aria-pressed",String((p.generos||[]).includes(b.dataset.genre))));
  countFilters();
}
function countFilters(){const p=prefs(),count=p.generos.length+Number(p.tipo!=="Todos")+Number(p.ano!=="Qualquer")+Number(Boolean(p.pais));$("#filter-count").textContent=count?"("+count+")":"";}
function remember(){countFilters();if($("#remember").checked)write(keys.prefs,prefs());$("#reset-search").hidden=!query&&!prefs().texto&&!hasFilter(prefs());}
function history() {
  const entries=read(keys.history,[]).slice(-6).reverse(); $("#history").hidden=!entries.length||!$("#remember").checked;
  $("#history-items").replaceChildren(...entries.map(p=>{const b=document.createElement("button");b.textContent=p.texto||[...(p.generos||[]),p.tipo!=="Todos"?p.tipo:"",p.ano!=="Qualquer"?p.ano:"",countries[p.pais]].filter(Boolean).join(" · ")||"Busca anterior";b.onclick=()=>{applyPrefs(p);$("#form").requestSubmit();};return b;}));
}
function setBusy(value){busy=value;const b=$("#form .primary");b.disabled=value;b.textContent=value?"Buscando…":"Buscar ↗";$("#more").disabled=value;}
async function json(url,payload) {
  const response=await fetch(url,payload?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)}:{});
  if(!response.ok)throw Error("Não consegui consultar o servidor. Tente novamente.");
  const data=await response.json();if(data.erro)throw Error("O catálogo está indisponível. Tente novamente.");return data;
}
async function search(e) {
  e.preventDefault();const p=prefs();
  if(!p.texto&&!hasFilter(p)) {$("#search-note").textContent="Escreva uma descrição ou escolha um filtro.";$("#description").focus();return;}
  const token=++revision; setBusy(true); remember(); query=p; resolved={};list=[]; canPage=false;pageNumber=13;message="Procurando títulos…";$("#search-note").textContent=message;renderResults();
  try {
    const past=$("#remember").checked?read(keys.history,[]):[],seen=$("#remember").checked?read(keys.seen,[]):[];
    const data=await json("/api/recomendar",{...p,historico:past,excluir_ids:seen,feedback});
    if(token!==revision)return;
    list=unique(data.recomendacoes||[]);resolved=data.filtros_resolvidos||{};
    if(resolved.em_alta)$("#order").value="trending";else if($("#order").value==="trending")$("#order").value="balanced";
    canPage=data.permite_mais===true&&/TMDB|TVmaze/.test(source);pageNumber=data.proxima_pagina||13;
    const quality=data.sinais_qualidade?.aplicado;
    const genres=resolved.generos?.join(" + ");
    const period=resolved.periodo_desde?" · desde "+resolved.periodo_desde:resolved.ano?" · "+resolved.ano:"";
    const provider=resolved.provedor_nome?(resolved.provedor_nome+" no Brasil"+(resolved.em_alta?" · popularidade atual no TMDB":"")):"";
    const filters=[genres,period,provider].filter(Boolean).join(" · ");
    const evidence=quality?"Nota mínima "+String(data.sinais_qualidade.nota_minima).replace(".",",")+
      " · ao menos "+Number(data.sinais_qualidade.votos_minimos).toLocaleString("pt-BR")+" avaliações":
      data.metodo==="filmografia"?"Filmografia ordenada por popularidade":"";
    message=data.aviso||[filters,evidence].filter(Boolean).join(" · ");
    if($("#remember").checked&&list.length){
      const entry={...p,generos:resolved.generos||p.generos,data:new Date().toISOString()};
      write(keys.history,[...past,entry].slice(-30));write(keys.seen,[...new Set([...seen,...list.map(f=>String(f.id))])].slice(-200));history();
    }
  } catch(err){if(token===revision)message=err.message;}
  finally{if(token===revision){setBusy(false);$("#search-note").textContent="";renderResults();if(view==="descobrir")$("#results-title").scrollIntoView({block:"start"});}}
}
function reset() {
  ++revision; setBusy(false);query=null;list=[];homeExtras=[];message="";resolved={};pageNumber=source==="TMDB"?16:21;canPage=/TMDB|TVmaze/.test(source);
  applyPrefs();localStorage.removeItem(keys.prefs);$("#search-note").textContent="";$("#order").value="balanced";renderResults();
}
async function more() {
  const token=revision, button=$("#more");button.disabled=true;
  try{const data=await json("/api/mais",{pagina:pageNumber,preferencias:{...query,...resolved,feedback},excluir_ids:(query?list:catalog).map(f=>String(f.id))});
    if(token!==revision)return;
    const current=query?list:catalog, merged=unique([...current,...(data.recomendacoes||[])]);
    message=merged.length===current.length?"Esta página não trouxe novos títulos.":"Mais "+(merged.length-current.length)+" títulos carregados.";
    if(query)list=merged;else {homeExtras=unique([...homeExtras,...(data.recomendacoes||[])]);catalog=merged;}
    pageNumber++;if(data.tem_mais===false)canPage=false;renderResults();
  }catch(err){if(token===revision){message=err.message;renderResults();}}finally{button.disabled=false;}
}
function similar(f) {
  const tags=new Set(f.generos||[]), themes=new Set((f.temas||[]).map(norm));
  return catalog.filter(c=>key(c)!==key(f)&&voteOf(c)?.voto!=="dislike").map(c=>{
    const n=(c.generos||[]).filter(g=>tags.has(g)).length;
    const t=(c.temas||[]).filter(g=>themes.has(norm(g))).length;
    return {c,score:(n+2*t)/(new Set([...(c.generos||[]),...tags]).size||1)};
  }).filter(x=>x.score>0).sort((a,b)=>b.score-a.score||byPopularity(a.c,b.c)).slice(0,4).map(x=>x.c);
}
function detailActions(f){
  const e=library[key(f)]||{};return '<div class="action-row"><button data-save aria-pressed="'+Boolean(e.saved)+'">'+(e.saved?"✓ Na minha lista":"+ Quero assistir")+'</button><button data-watched aria-pressed="'+Boolean(e.watched)+'">'+(e.watched?"✓ Já assisti":"Marcar como assistido")+'</button></div>'+voteButtons(f);
}
let detailVersion=0;
async function openDetail(f) {
  const k=index(f), token=++detailVersion;
  const dialog=$("#detail");if(!dialog.open)dialog.showModal();
  $("#detail-body").dataset.key=k;const related=similar(f);
  $("#detail-body").innerHTML='<div class="detail-main"><div class="detail-art">'+image(f)+'</div><div><small class="kicker">'+escapeHTML(f.tipo.toUpperCase())+'</small><h2 id="detail-title">'+escapeHTML(f.titulo)+'</h2><div class="meta">'+escapeHTML([f.ano,...(f.generos||[]),f.pais_nome].filter(Boolean).join(" · "))+'</div><p>'+escapeHTML(f.sinopse)+'</p><div id="detail-actions">'+detailActions(f)+'</div></div></div><div id="extras" class="detail-extra" role="status">Consultando ficha…</div><div class="similar">'+(related.length?'<h3>Títulos parecidos</h3>'+related.map(item=>'<button data-related="'+escapeHTML(index(item))+'">'+escapeHTML(item.titulo)+'</button>').join(""):"")+'</div>';
  dialog.scrollTop=0;const ident=tmdbId(f);
  let extra={};try{if(ident)extra=await json("/api/ficha/"+(f.tipo==="Série"?"tv":"movie")+"/"+ident);}catch{extra={indisponivel:true};}
  if(token!==detailVersion||!dialog.open)return;
  const lines=[[f.tipo==="Série"?"Criação":"Direção",extra.autoria?.join(", ")],["Elenco",extra.elenco?.join(", ")],["Duração",extra.duracao?extra.duracao+" min":""],["Temporadas",extra.temporadas]];
  const offers=Object.entries(extra.ofertas||{});
  const link=/^https:\/\/www\.themoviedb\.org\//.test(extra.link)?extra.link:"https://www.justwatch.com/br/busca?q="+encodeURIComponent(f.titulo);
  $("#extras").innerHTML=lines.filter(([,v])=>v).map(([label,v])=>'<p><b>'+label+'</b> · '+escapeHTML(v)+'</p>').join("")+
    '<h3>Onde assistir no Brasil</h3>'+(offers.length?offers.map(([name,providers])=>'<p><b>'+escapeHTML(name)+'</b> · '+escapeHTML(providers.join(", "))+'</p>').join("")+'<p>Disponibilidade fornecida por JustWatch.</p>':'<p>'+(extra.indisponivel?"A consulta está indisponível agora.":"Nenhuma oferta confirmada nesta ficha.")+'</p>')+'<a href="'+escapeHTML(link)+'" target="_blank" rel="noreferrer">Consultar disponibilidade ↗</a>';
}
function toggleState(f,action){
  const k=key(f), entry=library[k]||{item:f};
  if(entry[action])delete entry[action];else{entry[action]=Date.now();if(action==="watched")delete entry.saved;}
  if(entry.saved||entry.watched)library[k]=entry;else delete library[k];write(keys.library,library);
  toast(action==="saved"?(entry.saved?"Salvo em Quero assistir.":"Removido de Quero assistir."):(entry.watched?"Marcado como assistido.":"Marcação removida."));
}
function toggleVote(f,vote){
  const prev=voteOf(f),same=prev?.voto===vote;
  if(prev)feedback.splice(feedback.indexOf(prev),1);
  if(!same)feedback.push({id:String(f.id),tipo:f.tipo,chave:key(f),titulo:f.titulo,generos:f.generos,voto:vote});
  write(keys.feedback,feedback);toast(same?"Avaliação removida.":"Avaliação salva.");
}
document.addEventListener("click",e=>{
  const b=e.target.closest("button");if(!b)return;
  if(b.hasAttribute("data-dir")){const track=b.closest(".rail").querySelector(".track");track.scrollBy({left:track.clientWidth*.9*Number(b.dataset.dir),behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});return;}
  if(b.hasAttribute("data-related")){openDetail(titles.get(b.dataset.related));return;}
  const f=titles.get(b.closest("[data-key]")?.dataset.key);if(!f)return;
  if(b.hasAttribute("data-open")){openDetail(f);return;}
  if(b.hasAttribute("data-save"))toggleState(f,"saved");else if(b.hasAttribute("data-watched"))toggleState(f,"watched");else if(b.dataset.vote)toggleVote(f,b.dataset.vote);else return;
  const attr=b.hasAttribute("data-save")?"[data-save]":b.hasAttribute("data-watched")?"[data-watched]":'[data-vote="'+b.dataset.vote+'"]';
  const parent=b.closest(".card")?.parentElement?.closest("[id]")?.id;refresh();
  if($("#detail").open){$("#detail-actions").innerHTML=detailActions(f);$("#detail-actions").querySelector(attr)?.focus();}
  else if(parent){document.getElementById(parent)?.querySelector('[data-key="'+CSS.escape(key(f))+'"] '+attr)?.focus({preventScroll:true});}
});
$("#close").onclick=()=>$("#detail").close();$("#detail").addEventListener("close",()=>{detailVersion++;});
$("#detail").addEventListener("click",e=>{if(e.target===$("#detail")){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});
$("#spotlight").onclick=()=>{if(spotlightItem)openDetail(spotlightItem);};
$("#genres").innerHTML=genres.map(g=>'<button type="button" data-genre="'+g+'" aria-pressed="false">'+g+'</button>').join("");
function addCountries(options){const select=$("#country");for(const [code,name] of options)if(code&&!Array.from(select.options).some(o=>o.value===code))select.add(new Option(name,code));}
addCountries(Object.entries(countries));
for(let i=0;i<5;i++){const y=new Date().getFullYear()-i;$("#year").add(new Option(y,y));}
$("#remember").checked=read(keys.remember,true);$("#hide-watched").checked=read(keys.hide,false);applyPrefs($("#remember").checked?read(keys.prefs,{}):{});history();
$("#form").onsubmit=search;$("#form").oninput=()=>{remember();syncSpotlight();};
$("#description").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!busy)$("#form").requestSubmit();}};
$$("[data-prompt]").forEach(b=>b.onclick=()=>{$("#description").value=b.dataset.prompt;remember();$("#description").focus();});
$$("[data-genre]").forEach(b=>b.onclick=()=>{b.setAttribute("aria-pressed",String(b.getAttribute("aria-pressed")!=="true"));remember();});
$("#remember").onchange=()=>{write(keys.remember,$("#remember").checked);if(!$("#remember").checked)localStorage.removeItem(keys.prefs);else remember();history();};
$("#forget").onclick=()=>{[keys.history,keys.prefs,keys.feedback,keys.seen].forEach(k=>localStorage.removeItem(k));feedback.length=0;$("#remember").checked=false;write(keys.remember,false);reset();history();toast("Histórico e preferências apagados.");};
$("#reset-search").onclick=reset;$("#more").onclick=more;$("#order").onchange=renderResults;
$("#hide-watched").onchange=()=>{write(keys.hide,$("#hide-watched").checked);renderResults();};
$$("[data-shelf]").forEach(b=>b.onclick=()=>{shelf=b.dataset.shelf;renderLibrary();});
window.addEventListener("hashchange",navigate);window.addEventListener("resize",()=>$$(".track").forEach(syncRail));navigate();
async function initialize(){
  try{
    const sample=await json("/api/amostra");catalog=unique(sample.catalogo);catalog.forEach(index);trends=homeSelection(catalog);renderSpotlight(catalog);refresh();
    const data=await json("/api/catalogo");source=data.fonte;catalog=unique(data.catalogo||catalog);catalog.forEach(index);
    trendSource=data.em_alta_origem||"";trends=trendSource.startsWith("TMDB")?unique(data.em_alta):homeSelection(catalog);
    renderSpotlight(trends,trendSource.startsWith("TMDB"));
    const options=new Map(catalog.flatMap(f=>(f.pais_opcoes||[]).map(p=>[p.codigo,p.nome])));addCountries(options);
    catalogReady=true;if(!query){canPage=/TMDB|TVmaze/.test(source);pageNumber=source==="TMDB"?16:21;}
    $("#source").textContent="Catálogo · "+source;
    if(source.includes("TVmaze"))$("#source").innerHTML='Catálogo demonstrativo e <a href="https://www.tvmaze.com/" rel="noreferrer" target="_blank">TVmaze</a> (CC BY-SA)';
    refresh();
  }catch{$("#source").textContent=catalog.length?"Catálogo demonstrativo · atualização indisponível":"Catálogo indisponível";}
}
initialize();

