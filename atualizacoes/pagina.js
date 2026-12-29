"use strict";
const byId = id => document.getElementById(id);
const {edital, itens, monitor, boletim} = JSON.parse(byId("catalog").textContent);
const discipline = byId("disc"), topic = byId("topic"), order = byId("order");
const feed = byId("feed"), outside = byId("outside"), bell = byId("bell");
const linked = itens.filter(i => i.item);
const others = itens.filter(i => !i.item);
const key = "juridico.pcmg.vistas.01-2024" + (boletim ? ".publica" : "");
const stamp = i => i.id + "@" + i.data;
let seen = new Set();
try {
  const saved = JSON.parse(localStorage.getItem(key) || "[]");
  if (Array.isArray(saved)) seen = new Set(saved);
} catch { byId("storage").hidden = false; }

let filtered = [], onlyUnread = false, essentialOnly = false;
const must = byId("must");
const weight = i => i.leitura?.nivel || 4;
const opened = new Set();
const date = iso => iso.split("-").reverse().join("/");
// Só formatar metadados. O extrato oficial e os números de normas ficam intactos.
function displayDates(text) {
  return text.replace(/\b(\d{1,2})\s*([./])\s*(\d{1,2})\s*\2\s*(\d{4})\b/g,
    (match, day, sep, month, year) => {
      const value = new Date(Date.UTC(+year, +month-1, +day));
      if (value.getUTCFullYear() !== +year || value.getUTCMonth() !== +month-1 || value.getUTCDate() !== +day) return match;
      return day.padStart(2,"0") + "/" + month.padStart(2,"0") + "/" + year;
    });
}
function reference(i) {
  const text = displayDates(i.contexto);
  if (i.origem !== "Planalto" || i.publicacao !== "DOU") return text;
  const parts = text.match(/^(.+?),\s*de\s+(\d{2}\/\d{2}\/\d{4})\s+Publicad[ao]\s+no\s+DOU\s+(?:de\s+)?(\d{2}\/\d{2}\/\d{4})\s*[-–—]?\s*(.*)$/i);
  if (!parts || parts[3] !== date(i.data)) return text;
  return [parts[2] === parts[3] ? "" : "Data da norma · " + parts[2], parts[4]].filter(Boolean).join(" · ");
}
function tag(type, css, text) {
  const el = document.createElement(type);
  if (css) el.className = css;
  if (text) el.textContent = text;
  return el;
}
function link(url, text) {
  const a = tag("a", "", text + " ↗");
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}
function options(el, values, placeholder) {
  const previous = el.value;
  const unique = [...new Set(values)].sort((a,b) => a.localeCompare(b, "pt-BR"));
  el.replaceChildren(new Option(placeholder, ""), ...unique.map(v => new Option(v, v)));
  if (unique.includes(previous)) el.value = previous;
}
function mark(items, value, focus) {
  for (const i of items) {
    if (value) seen.add(stamp(i));
    else seen.delete(stamp(i));
  }
  try { localStorage.setItem(key, JSON.stringify([...seen])); }
  catch { byId("storage").hidden = false; }
  if (linked.every(i => seen.has(stamp(i)))) onlyUnread = false;
  render();
  const next = byId(focus) || feed.querySelector(".toggle") || byId("reset");
  next.focus({preventScroll:true});
}

function comparison(i) {
  const change = i.tipo === "mudanca";
  const area = tag("section", "compare " + i.tipo);
  area.append(tag("h3", "", change ? "Antes × Agora" : "Comparação de situações"));
  const columns = tag("div", "pair");
  const sides = change
    ? [["Antes · " + i.fontes[1].nome, i.antes], ["Agora · " + i.fontes[0].nome, i.agora]]
    : [[i.casoA, i.textoA],[i.casoB, i.textoB]];
  for (const [title, text] of sides) {
    const side = tag("div");
    side.append(tag("b", "", title), tag("p", "", text));
    columns.append(side);
  }
  area.append(columns);
  return area;
}
function timeline(rows) {
  const section = tag("section","compare mudanca study");
  section.append(tag("h3","","Antes × Agora"));
  for (const [title, before, after] of rows) {
    const pair = tag("div","pair");
    for (const [label, value] of [["Antes",before],["Agora",after]]) {
      const side = tag("div");
      side.append(tag("b","",label),tag("p","",value));
      pair.append(side);
    }
    section.append(tag("h4","",title), pair);
  }
  return section;
}

function provisions(lines, expanded) {
  const box = tag("details","legal");
  box.open = expanded;
  box.append(tag("summary","","Dispositivos da norma"));
  let target = box;
  for (const line of lines) {
    const article = line.match(/^([“"]?)(Art\.\s*\d+(?:\.\d{3})*(?:-[A-Z])?)/);
    if (article) {
      target = tag("details","article-text");
      const label = article[2] + (article[1] ? " · Nova redação" : "");
      target.append(tag("summary","",label));
      box.append(target);
    }
    const p = tag("p","",line);
    if (/\b(ressalva\w*|exceto|salvo|pena|revog\w*|vetado|prazo|entra em vigor)\b/i.test(line)) p.className="notable";
    target.append(p);
  }
  return box;
}

function body(i) {
  const detail = tag("div", "detail");
  detail.id = "body-" + i.id;
  detail.hidden = !opened.has(i.id);
  if (i.tipo === "oficial") {
    const text = tag("div", "copy");
    const contexto = reference(i);
    const tema = i.fontes[0].url.endsWith(".csv") || i.referencia.startsWith("Tese oficial");
    if (tema) text.append(tag("h3", "", "Contexto"), tag("p", "", contexto));
    if (i.nota) text.append(tag("h3", "", "Na prática"), tag("p", "", i.nota));
    const destaque = i.destaque;
    const norma = i.norma;
    const auto = destaque?.automatico;
    if (destaque?.comparar) detail.append(timeline(destaque.comparar));
    else if (norma?.pares) detail.append(timeline(norma.pares));
    for (const [label,value] of destaque?.detalhes || []) {
      text.append(tag("h3","",label),tag("p","",value));
    }
    if (i.origem === "Planalto" && !destaque) {
      text.append(tag("h3","","Em conferência"),tag("p","","Só a ementa foi confirmada. Consulte o texto da norma para conferir os dispositivos e a vigência."));
    }
    const source = tag("div", "source");
    if (destaque?.fonte) source.append(link(destaque.fonte,"Decisão do STF"));
    const dest = i.origem === "Planalto" ? "Texto da norma" :
      i.fontes[0].url.endsWith(".csv") ? "Temas repetitivos (CSV)" : i.fontes[0].nome;
    source.append(link(i.fontes[0].url, dest));
    if (destaque?.anterior) source.append(link(destaque.anterior,"Redações anteriores"));
    else if (norma?.pares) {
      for (const url of new Set(norma.pares.map(p=>p[3]))) source.append(link(url,"Redações anteriores"));
    }
    const veto = destaque?.veto || norma?.veto;
    if (veto) source.append(link(veto,"Mensagem de veto"));
    for (const extra of i.fontes.slice(1)) source.append(link(extra.url, extra.nome));
    if (text.children.length) detail.append(text);
    if (norma) detail.append(provisions(norma.linhas,Boolean(auto)));
    if (i.fundamento) {
      const more = tag("details","legal");
      more.append(tag("summary","","Fundamentos do STJ"));
      for (const p of i.fundamento.split("\n")) more.append(tag("p","",p));
      detail.append(more);
    }
    if (destaque) {
      const original = tag("details","original");
      const label = i.fontes[0].url.includes("legis.senado.leg.br") ? "Ver ementa do Senado" :
        i.origem === "Planalto" ? "Ver ementa do Planalto" : i.edicao_stf ? "Ver resumo do STF" :
        i.origem === "STJ" && !tema ? "Ver destaque do STJ" : "Ver tese completa";
      original.append(tag("summary","",label),tag("p","",i.resumo));
      detail.append(original);
    }
    if (!tema && contexto) detail.append(tag("p","info",contexto));
    detail.append(source,tag("p","info",(auto ? "Leitura automática da fonte" : destaque ? "Síntese editorial" : "Extrato oficial") + " · Consulta em " + date(norma?.consulta || i.fontes[0].consulta)));
    if (!veto && i.origem === "Planalto" && /Mensagem de veto\s*$/i.test(i.resumo)) {
      detail.append(tag("p","info","O Planalto também indica mensagem de veto."));
    }
    return detail;
  }
  const copy = tag("div", "copy");
  const title = i.tipo === "entendimento" ? "Entendimento firmado"
    : i.origem === "Planalto" ? "Alteração" : "Decisão";
  for (const [label, text] of [["Contexto", i.contexto],[title, i.decisao],["Na prática", i.pratica]]) {
    copy.append(tag("h3", "", label), tag("p", "", text));
  }
  detail.append(copy);
  if (i.tipo !== "entendimento") detail.append(comparison(i));
  const sources = tag("div", "source", "Fonte oficial");
  for (const f of i.fontes) sources.append(link(f.url, f.nome));
  detail.append(sources);
  if (i.datas) detail.append(tag("p", "info", displayDates(i.datas)));
  return detail;
}
function card(i) {
  const article = tag("article");
  article.id = i.id;
  if (i.tipo === "oficial") article.classList.add("oficial");
  const meta = tag("div", "meta");
  const viaSenado = i.origem === "STF" && i.fontes[0].url.startsWith("https://legis.senado.leg.br/");
  const kind = tag("div", "type", i.destaque?.titulo ? i.origem + " · " + i.titulo :
    viaSenado ? "STF · Senado" : i.origem);
  const unread = i.item && !seen.has(stamp(i));
  if (unread) {
    const dot = tag("span", "dot");
    dot.setAttribute("role", "img");
    dot.setAttribute("aria-label", "Não vista");
    kind.prepend(dot);
  }
  const when = tag("time", "", i.publicacao + " · " + date(i.data));
  when.dateTime = i.data;
  meta.append(kind, when);
  const heading = tag("h2");
  const norma = i.tipo === "oficial" && i.origem === "Planalto";
  const toggle = tag("button", "toggle", i.destaque?.titulo || i.titulo);
  const detail = body(i);
  toggle.setAttribute("aria-controls", detail.id);
  toggle.setAttribute("aria-expanded", String(!detail.hidden));
  toggle.onclick = () => {
    detail.hidden = !detail.hidden;
    toggle.setAttribute("aria-expanded", String(!detail.hidden));
    if (detail.hidden) opened.delete(i.id);
    else opened.add(i.id);
  };
  heading.append(toggle);
  const binding = tag("div", "binding", i.disciplina + " / " + i.topico);
  if (i.item) {
    const [label, page] = edital.itens[i.item];
    const editalRef = link(edital.url + "#page=" + page, "Edital " + i.item);
    editalRef.title = label;
    binding.append(editalRef);
  }
  const foot = tag("div", "foot");
  if (i.tipo !== "oficial" || i.edicao_stf) foot.append(tag("span","",i.referencia));
  if (i.item) {
    const button = tag("button", "", unread ? "Marcar como vista" : "Marcar como não vista");
    button.id = "read-" + i.id;
    button.onclick = () => mark([i], unread, button.id);
    foot.append(button);
  }
  const summary = i.destaque?.texto || (norma ? i.resumo.replace(/\s+Mensagem de veto\s*$/i,"") : i.resumo);
  if (i.destaque) article.classList.add("curated");
  if (i.leitura) {
    const {nivel, motivo, incidencia, prova} = i.leitura;
    const rank = tag("details", "history");
    const badge = document.querySelector("#criteria .rank-" + nivel).cloneNode(true);
    kind.prepend(badge);
    rank.append(tag("summary","","Por que esta prioridade?"),tag("p","",motivo));
    if (nivel === 1) article.classList.add("essential");
    if (incidencia) {
      const counts = tag("span", "counts");
      counts.append(tag("span","","Provas com o tema"));
      for (const [key,label] of [["pcmg","PCMG"],["fgv","FGV"],["geral","Geral"]]) {
        counts.append(tag("span","",label + " " + incidencia[key]));
      }
      rank.append(counts);
    }
    if (prova?.length) {
      const refs = tag("div","source examples","Tema na PCMG 2025 · Tipo 1");
      for (const q of prova) refs.append(link(q.url, "Q" + q.numero));
      rank.append(refs);
    }
    detail.append(rank);
  }
  article.append(meta, heading, tag("p","summary", summary), binding, detail, foot);
  return article;
}

function render() {
  const unread = linked.filter(i => !seen.has(stamp(i)));
  const pool = onlyUnread ? unread : linked;
  options(discipline, pool.map(i => i.disciplina), "Todas as disciplinas");
  const selected = pool.filter(i => !discipline.value || i.disciplina === discipline.value);
  options(topic, selected.map(i => i.topico), "Todos os tópicos");
  const matches = selected.filter(i => !topic.value || i.topico === topic.value);
  const essentials = matches.filter(i => weight(i) === 1);
  must.textContent = "Só essenciais (" + essentials.length + ")";
  must.disabled = !essentialOnly && !essentials.length;
  must.setAttribute("aria-pressed", String(essentialOnly));
  filtered = (essentialOnly ? essentials : matches).sort((a,b) =>
    (order.value === "priority" && weight(a)-weight(b)) ||
    (order.value === "asc" ? 1 : -1) * a.data.localeCompare(b.data));
  bell.disabled = !unread.length;
  bell.setAttribute("aria-pressed", String(onlyUnread));
  bell.querySelector("span").textContent = onlyUnread ? "Ver todas" :
    unread.length ? unread.length + (unread.length === 1 ? " não vista" : " não vistas") : "Tudo visto";
  byId("count").textContent = filtered.length + (filtered.length === 1 ? " atualização" : " atualizações");
  byId("reset").hidden = !discipline.value && !topic.value && order.value === "priority" && !onlyUnread && !essentialOnly;
  byId("all").hidden = filtered.every(i => seen.has(stamp(i)));
  feed.replaceChildren(...filtered.map(card));
  if (!filtered.length) feed.append(tag("p","empty","Nenhuma atualização com estes filtros."));
  outside.hidden = onlyUnread || essentialOnly || !!discipline.value || !!topic.value || !others.length;
}
function reset(unread) {
  onlyUnread = unread;
  essentialOnly = false;
  discipline.value = topic.value = "";
  order.value = "priority";
  render();
}
byId("edital").href = edital.url;
byId("edital").target = "_blank";
byId("edital").rel = "noopener noreferrer";
byId("all").onclick = () => mark(filtered, true, "");
byId("reset").onclick = () => reset(false);
bell.onclick = () => reset(!onlyUnread);
must.onclick = () => {essentialOnly = !essentialOnly;render();};
discipline.onchange = () => {topic.value = "";render();};
topic.onchange = order.onchange = render;
outside.querySelector("summary").textContent = "Sem vínculo identificado com o edital (" + others.length + ")";
outside.querySelector("div").replaceChildren(...others.map(card));
// inicio-local
if (monitor) {
  const box = byId("monitor");
  box.hidden = false;
  const sources = monitor.fontes;
  const failures = sources.filter(f => f.resultado === "falha");
  const stale = sources.some(f => Date.now() - Date.parse(f.tentativa || monitor.hora) > 36*3600000);
  const stamp = value => new Date(value).toLocaleString("pt-BR", {dateStyle:"short", timeStyle:"short"});
  box.classList.toggle("warn", !!failures.length || stale);
  const counted = sources.length - failures.length;
  const parcialSTF = sources.some(f => f.nome.startsWith("Senado · STF ") && f.registros && !f.erro);
  box.querySelector("summary").textContent = (stale ? "Coleta atrasada · " : "Última coleta · ") +
    stamp(monitor.hora) + " · " + counted + "/" + sources.length + " consultas concluídas" +
    (failures.length ? " · Falhas: " + [...new Set(failures.map(f => f.nome.split(" · ")[0]))].join(", ") : "") +
    (monitor.stf?.planilha?.ultima ? " · Planilha STF até " + monitor.stf.planilha.ultima : parcialSTF ? " · Acórdãos via Senado" : "");
  const details = box.querySelector("div");
  details.append(tag("p", "", "Cobertura parcial. Em caso de falha, a edição conserva a última coleta válida. Pendências de conferência ficam fora do sino."));
  const stf = monitor.stf;
  if (stf?.planilha) {
    const x = stf.planilha;
    const info = tag("p", "", "");
    const partes = [x.acesso, x.erro_local];
    if (x.divulgacao) partes.push("Informativo " + x.ultima + " divulgado em " + date(x.divulgacao));
    if (x.modificado) partes.push("Planilha modificada em " + stamp(x.modificado));
    if (x.ultima) partes.push(({direta:"Coleta direta", navegador:"Download pelo navegador", base:"Cópia inicial"})[x.via] + " de " + date(x.consulta.slice(0,10)) +
      " · " + x.cartoes + " cartões · " + x.pendencias + " para conferir");
    if (stf.lacunas_xlsx?.length) partes.push("Edições ausentes na planilha: " + stf.lacunas_xlsx.join(", "));
    info.append(partes.filter(Boolean).join(" · ")+" · ",link(x.url,"Baixar planilha oficial"));
    details.append(info);
  }
  if (stf?.erro) details.append(tag("p", "", "Recebimento de arquivos do STF indisponível."));
  if (stf && !stf.erro) {
    const aviso = tag("p", "", "Informativos do STF · ");
    const partes = [];
    if (stf.recortes.length) partes.push("Seleção manual: " + stf.recortes.join(", "));
    if (stf.previstas_sem_registro.length) partes.push("Conteúdo a conferir: " + stf.previstas_sem_registro.join(", "));
    aviso.append(partes.join(" · ") + " · ",link(stf.calendario, "Calendário consultado em " + date(stf.consulta)));
    details.append(aviso);
    const pendentes = [];
    if (stf.documentos.length) pendentes.push("Informativos: " + stf.documentos.join(", "));
    if (stf.avisos.length) pendentes.push("Avisos por e-mail: " + stf.avisos.join(", "));
    pendentes.push(...stf.tabelas);
    if (pendentes.length) details.append(tag("p", "", "Recebidos para conferência · " + pendentes.join(" · ")));
    if (stf.recusados) details.append(tag("p", "", "Arquivos sem validação: " + stf.recusados));
  }
  if (failures.some(f => f.nome === "STF · Informativos")) {
    const aviso = tag("p", "", "Informativo semanal disponível por e-mail no ");
    aviso.append(link("https://cms.stf.jus.br/post-ouvidoria/stf-push/", "STF-Push"));
    details.append(aviso);
  }
  for (const f of [...failures, ...sources.filter(s => s.resultado !== "falha")]) {
    const row = tag("div", "monitor-row");
    const status = f.tabela && !f.erro
      ? "Tabela de " + date(f.tabela) + " · " + f.registros + " linhas para comparação"
      : (f.erro || f.resultado);
    row.append(link(f.url, f.nome),tag("span", "", status +
      (f.pendencias ? " · Para conferir: " + f.pendencias : "")),
      tag("span", "", "Verificação " + stamp(f.tentativa) +
      (f.erro ? (f.sucesso ? " · Último sucesso " + stamp(f.sucesso) : " · Sem coleta válida") : "")));
    details.append(row);
  }
}
// fim-local
if (boletim) {
  const box = byId("monitor");
  box.hidden = false;
  const late = Date.now() - Date.parse(boletim.dia+"T00:00:00-03:00") > 8*86400000;
  box.classList.toggle("warn", late || !!boletim.lacunas.length);
  box.querySelector("summary").textContent = (late ? "Coleta atrasada · " : "Coleta de ") + date(boletim.dia) +
    (boletim.informativo ? " · Planilha STF até o nº " + boletim.informativo : "") +
    (boletim.parcial.length || boletim.lacunas.length ? " · Cobertura parcial" : "");
  const info = box.querySelector("div");
  if (boletim.parcial.length) info.append(tag("p", "", "Consultas incompletas em " + boletim.parcial.join(", ") + ". Mantivemos os últimos dados disponíveis."));
  if (boletim.consulta) info.append(tag("p", "", "Planilha do STF conferida em " + date(boletim.consulta) + ". A seleção inclui apenas parte dos julgados."));
  if (boletim.lacunas.length) info.append(tag("p", "", "Edições ausentes na planilha do STF · " + boletim.lacunas.join(", ")));
  if (location.protocol === "https:") {
    let lastCheck = Date.now();
    async function checkVersion() {
      if (document.hidden || Date.now()-lastCheck < 3600000) return;
      lastCheck = Date.now();
      try {
        const response = await fetch(location.pathname, {cache:"no-store", credentials:"omit"});
        if (!response.ok) return;
        const version = (await response.text()).match(/<meta name="edicao-versao" content="([a-f0-9]{64})">/);
        if (version && version[1] !== document.querySelector('meta[name="edicao-versao"]').content) {
          const refresh = tag("button", "", "Atualizar lista");
          refresh.onclick = () => location.reload();
          byId("count").after(refresh);
          lastCheck = Infinity;
        }
      } catch { /* A versão já aberta continua disponível. */ }
    }
    document.addEventListener("visibilitychange", checkVersion);
    setInterval(checkVersion, 3600000);
  }
}
byId("edition").textContent = (monitor || boletim ? "Seleção editorial e extratos oficiais" : "Seleção manual") +
  " · Marcações apenas neste navegador.";
render();
