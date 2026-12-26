const state = {
  view: "workspace",
  examples: [],
  activeExampleId: null,
  hop: "auto",
  method: "full",
  loading: false,
  health: null,
  metrics: null,
  ga: null,
  lastResult: null,
  lastComparison: null,
};

const METHOD_LABEL = {
  full: "完整方法",
  hybrid: "A* + MCTS",
  astar: "A*",
  mcts: "MCTS",
  bfs: "BFS",
};

const HOP_LABEL = { 1: "1-hop", 2: "2-hop", 3: "3-hop" };

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

function escapeHTML(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function formatNumber(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return Number(value).toLocaleString("en-US");
}

function percent(value, digits = 1) {
  if (value === null || value === undefined) return "—";
  return `${(Number(value) * 100).toFixed(digits)}%`;
}

async function fetchJSON(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

function showError(message) {
  const banner = $("#error-banner");
  banner.textContent = message;
  banner.hidden = false;
}

function clearError() {
  const banner = $("#error-banner");
  banner.textContent = "";
  banner.hidden = true;
}

function switchView(view) {
  if (!["workspace", "dashboard", "about"].includes(view)) view = "workspace";
  state.view = view;
  $$(".view").forEach((panel) => panel.classList.toggle("is-active", panel.dataset.viewPanel === view));
  $$(".nav-item").forEach((item) => item.classList.toggle("is-active", item.dataset.view === view));
  window.history.replaceState(null, "", `#${view}`);
  if (view === "dashboard") renderDashboard();
  if (view === "workspace") window.scrollTo({ top: 0, behavior: "smooth" });
}

function setActiveExample(id) {
  state.activeExampleId = id;
  $$(".example-card").forEach((card) => card.classList.toggle("is-active", card.dataset.id === id));
}

function setHop(hop) {
  state.hop = String(hop);
  $$("#hop-segment button").forEach((button) => button.classList.toggle("is-active", button.dataset.hop === state.hop));
}

function setMethod(method) {
  state.method = method;
  $$("#method-segment button").forEach((button) => button.classList.toggle("is-active", button.dataset.method === method));
}

function selectedQuestion() {
  return $("#question-input").value.trim();
}

function currentHop() {
  return state.hop === "auto" ? null : Number(state.hop);
}

function loadExample(example, focus = false) {
  $("#question-input").value = example.question;
  setHop(example.hop);
  setActiveExample(example.id);
  clearError();
  if (focus) $("#btn-run").focus();
}

function renderExamples() {
  const strip = $("#example-strip");
  strip.innerHTML = state.examples
    .map(
      (example, index) => `
      <button class="example-card" type="button" data-id="${escapeHTML(example.id)}" aria-label="${escapeHTML(example.title)}">
        <span class="example-kicker">
          <span>${String(index + 1).padStart(2, "0")} · ${escapeHTML(example.title)}</span>
          <span class="example-hop">${escapeHTML(example.hop)}-hop</span>
        </span>
        <strong>${escapeHTML(example.question)}</strong>
        <small>${escapeHTML(example.note || "点击加载")}</small>
      </button>`
    )
    .join("");
  $$(".example-card", strip).forEach((card) => {
    card.addEventListener("click", () => {
      const example = state.examples.find((item) => item.id === card.dataset.id);
      if (example) loadExample(example, true);
    });
  });
}

function setLoading(loading, text = "正在检索路径、验证证据…") {
  state.loading = loading;
  $("#btn-run").disabled = loading;
  $("#btn-compare").disabled = loading;
  const loadingBox = $("#result-loading");
  if (loading) {
    $("#result-empty").hidden = true;
    $("#result-content").hidden = true;
    loadingBox.hidden = false;
    const strong = $("strong", loadingBox);
    if (strong) strong.textContent = text;
  } else {
    loadingBox.hidden = true;
  }
}

function renderLLMHint(hint) {
  if (!hint) {
    return `
      <div class="tag-row"><span class="mini-tag blue">LLM 接口</span><span class="mini-tag">离线解析器</span></div>
      <p class="insight-note">当前问题未命中 LLM 缓存；主实验使用确定性语义解析器。配置 <code>KG_LLM_*</code> 后可启用实时 LLM 语义计划。</p>`;
  }
  return `
    <div class="tag-row"><span class="mini-tag amber">LLM 语义缓存</span><span class="mini-tag">${escapeHTML(hint.provider || "llm")}</span></div>
    <div class="insight-list">
      <div class="insight-row"><span>BRIDGE</span><strong>${escapeHTML(hint.bridge || "NONE")}</strong></div>
      <div class="insight-row"><span>TARGET</span><strong>${escapeHTML(hint.target || "—")}</strong></div>
      <div class="insight-row"><span>响应时延</span><strong>${hint.latency_ms ? `${Number(hint.latency_ms).toFixed(0)} ms` : "—"}</strong></div>
    </div>
    <p class="insight-note">该提示由本地 Qwen 指令模型生成并缓存，用于演示可插拔 LLM 语义引导；搜索排序仍由解析器与检索共同决定。</p>`;
}

function renderEvidence(evidence) {
  if (!evidence || !evidence.length) {
    return `<div class="evidence-empty">没有可回溯的证据链。</div>`;
  }
  return `<ol class="evidence-list">${evidence
    .slice(0, 5)
    .map(
      (item) => `
      <li class="evidence-item">
        <span class="evidence-no">${escapeHTML(item.step)}</span>
        <span class="evidence-text">
          <strong>${escapeHTML(item.source)} <span class="chain-arrow">—${escapeHTML(item.relation)}→</span> ${escapeHTML(item.target)}</strong>
          <small>${escapeHTML(item.action)} · ${escapeHTML(item.triple ? item.triple.join(" | ") : "")}</small>
        </span>
      </li>`
    )
    .join("")}</ol>`;
}

function renderResult(data) {
  state.lastResult = data;
  const content = $("#result-content");
  const empty = $("#result-empty");
  const badge = $("#result-method");
  badge.textContent = (data.method || "full").toUpperCase();
  empty.hidden = true;
  content.hidden = false;

  if (!data.found) {
    content.innerHTML = `
      <div class="result-summary">
        <div class="result-found-label">
          <span>ABSTAIN / INSUFFICIENT EVIDENCE</span>
          <strong>证据不足，暂不回答</strong>
          <small>系统没有在知识图谱中找到符合约束的可执行路径。</small>
        </div>
        <div class="confidence-ring" style="--value:0"><span>0%</span></div>
      </div>
      <div class="result-abstain" style="margin-top:16px">
        <div class="abstain-kicker"><span class="abstain-icon">!</span><span>拒答说明</span></div>
        <h4>拒绝使用其它关系替代回答</h4>
        <p>${escapeHTML(data.abstain_reason || "没有找到支持答案的证据路径。")}</p>
      </div>
      <div class="result-facts">
        <div class="result-fact"><span>REACH CALLS</span><strong>${formatNumber(data.search?.reach_calls)}</strong><small>KG 路径验证</small></div>
        <div class="result-fact"><span>LATENCY</span><strong>${data.search?.elapsed_ms ? `${data.search.elapsed_ms} ms` : "—"}</strong><small>搜索层耗时</small></div>
        <div class="result-fact"><span>HOP</span><strong>${data.hop || "—"}</strong><small>推理深度</small></div>
      </div>`;
    renderInsights(data);
    return;
  }

  const confidence = Math.min(1, Math.max(0, Number(data.confidence?.top || 0)));
  const answers = data.answers || [];
  const shown = answers.slice(0, 12);
  const more = Math.max(0, (data.answer_count || answers.length) - shown.length);
  const path = data.path || {};
  const candidates = data.candidates || [];

  content.innerHTML = `
    <div class="result-summary">
      <div class="result-found-label">
        <span>FOUND · VERIFIED ANSWER</span>
        <strong>找到 ${formatNumber(data.answer_count || answers.length)} 个答案</strong>
        <small>每个答案都来自可执行路径，证据链可在下方回溯。</small>
      </div>
      <div class="confidence-ring" style="--value:${(confidence * 100).toFixed(0)}">
        <span>${(confidence * 100).toFixed(0)}%</span>
      </div>
    </div>
    <ul class="answer-list">
      ${shown.map((answer) => `<li class="answer-chip">${escapeHTML(answer)}</li>`).join("")}
      ${more ? `<li class="answer-more">+ ${formatNumber(more)} 个答案</li>` : ""}
    </ul>
    <div class="result-path">
      <div class="result-path-label"><span>EXECUTABLE PATH</span><code>${escapeHTML(path.id || "")}</code></div>
      <div class="chain-pill">${escapeHTML(path.chain || "—")}</div>
    </div>
    <div class="evidence-block">
      <h4>证据链（示例答案）</h4>
      ${renderEvidence(data.evidence)}
    </div>
    <div class="result-facts">
      <div class="result-fact"><span>ANSWER COUNT</span><strong>${formatNumber(data.answer_count || answers.length)}</strong><small>去重后的答案集合</small></div>
      <div class="result-fact"><span>PATH SCORE</span><strong>${Number(data.score || 0).toFixed(2)}</strong><small>语义 + 检索 + 校准</small></div>
      <div class="result-fact"><span>KG CHECKS</span><strong>${formatNumber(data.search?.reach_calls)}</strong><small>路径验证次数</small></div>
    </div>
    <table class="candidate-table" aria-label="候选路径">
      <thead><tr><th>#</th><th>候选路径</th><th>得分</th><th>答案数</th><th>标记</th></tr></thead>
      <tbody>
        ${candidates
          .slice(0, 5)
          .map(
            (candidate, index) => `
            <tr class="${index === 0 ? "best-row" : ""}">
              <td>${String(index + 1).padStart(2, "0")}</td>
              <td>${escapeHTML(candidate.chain || candidate.path?.chain || "")}</td>
              <td class="score-cell">${Number(candidate.score || 0).toFixed(2)}</td>
              <td class="score-cell">${formatNumber(candidate.answer_count)}</td>
              <td>${(candidate.sources || []).join(" + ") || (index === 0 ? "winner" : "")}</td>
            </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
  renderInsights(data);
}

function renderInsights(data) {
  const insights = $("#insight-grid");
  insights.hidden = false;
  const semantic = data.semantic || {};
  const retrieval = data.retrieval || {};
  const search = data.search || {};
  const weights = data.weights || {};

  $("#insight-semantic").innerHTML = `
    <div class="panel-label">SEMANTIC GUIDE</div>
    <h4>语义解析</h4>
    <div class="tag-row">
      <span class="mini-tag">TARGET · ${escapeHTML(semantic.target_cn || "未知")}</span>
      <span class="mini-tag blue">BRIDGE · ${escapeHTML(semantic.bridge_cn || "—")}</span>
    </div>
    <div class="insight-list">
      <div class="insight-row"><span>主题实体类型</span><strong>${escapeHTML(data.entity_kind || data.entity || "—")}</strong></div>
      <div class="insight-row"><span>期望方向</span><strong>${semantic.expected_sign === "-" ? "逆向" : semantic.expected_sign === "+" ? "正向" : "—"}</strong></div>
      <div class="insight-row"><span>首跳动作</span><strong>${escapeHTML(semantic.expected_bridge_action || "—")}</strong></div>
      <div class="insight-row"><span>检索最高路径</span><strong>${escapeHTML((retrieval.top_path || []).join(" → ") || "—")}</strong></div>
    </div>
    ${renderLLMHint(data.llm_hint)}`;

  const neighbors = retrieval.neighbors || [];
  $("#insight-retrieval").innerHTML = `
    <div class="panel-label">CONTRASTIVE RETRIEVAL</div>
    <h4>少样本对比检索</h4>
    <div class="tag-row">
      <span class="mini-tag blue">POS − 0.2 × NEG</span>
      <span class="mini-tag">${escapeHTML(retrieval.contrastive_gap !== undefined ? `gap ${Number(retrieval.contrastive_gap).toFixed(2)}` : "TF-IDF")}</span>
    </div>
    <div class="insight-list">
      ${neighbors
        .slice(0, 3)
        .map(
          (neighbor) => `
          <div class="insight-row">
            <span>${escapeHTML((neighbor.path || []).slice(-1)[0] || "")}</span>
            <strong>${Number(neighbor.similarity || 0).toFixed(2)}</strong>
          </div>`
        )
        .join("")}
    </div>
    <p class="insight-note">原型来自每类路径的少量训练模板；对比式重加权让“最像的竞争路径”也参与打分。</p>`;

  $("#insight-search").innerHTML = `
    <div class="panel-label">SEARCH & CALIBRATION</div>
    <h4>搜索诊断</h4>
    <div class="tag-row">
      <span class="mini-tag">${escapeHTML(data.method?.toUpperCase() || "FULL")}</span>
      <span class="mini-tag blue">${search.simulations ? `${search.simulations} simulations` : "path trie"}</span>
    </div>
    <div class="insight-list">
      <div class="insight-row"><span>候选叶子数</span><strong>${formatNumber(search.leaves)}</strong></div>
      <div class="insight-row"><span>KG 验证次数</span><strong>${formatNumber(search.reach_calls)}</strong></div>
      <div class="insight-row"><span>扩展节点 / 模拟</span><strong>${formatNumber(search.expanded_nodes)}</strong></div>
      <div class="insight-row"><span>搜索层耗时</span><strong>${search.elapsed_ms ? `${search.elapsed_ms} ms` : "—"}</strong></div>
      <div class="insight-row"><span>权重</span><strong>R ${Number(weights.retrieval || 0).toFixed(1)} · T ${Number(weights.target || 0).toFixed(1)} · B ${Number(weights.bridge || 0).toFixed(1)}</strong></div>
    </div>
    <p class="insight-note">A* 通过优先队列只验证高价值叶子；MCTS 用 UCT 探索同一候选假设空间。</p>`;
}

function renderComparison(all) {
  const panel = $("#comparison-panel");
  const content = $("#comparison-content");
  const methods = ["bfs", "astar", "mcts", "hybrid", "full"];
  const results = all.results || {};
  panel.hidden = false;
  content.innerHTML = `
    <table class="comparison-table">
      <thead><tr><th>方法</th><th>状态</th><th>答案数</th><th>命中路径</th><th>KG 验证</th><th>耗时</th></tr></thead>
      <tbody>
        ${methods
          .map((method) => {
            const result = results[method] || {};
            const isFull = method === "full";
            const reach = result.search?.reach_calls ?? "—";
            const elapsed = result.search?.elapsed_ms ? `${result.search.elapsed_ms} ms` : "—";
            return `
              <tr>
                <td class="method-name ${isFull ? "best" : ""}">${escapeHTML(METHOD_LABEL[method] || method)}</td>
                <td>${result.found ? `<span class="comparison-found">${escapeHTML(result.path?.chain || "已找到")}</span>` : `<span class="comparison-abstain">证据不足</span>`}</td>
                <td>${result.found ? formatNumber(result.answer_count) : "0"}</td>
                <td>${result.found ? escapeHTML((result.path?.actions || []).join(" → ")) : "—"}</td>
                <td>${formatNumber(reach)}</td>
                <td>${elapsed}</td>
              </tr>`;
          })
          .join("")}
      </tbody>
    </table>
    <p class="table-note">对比使用同一语义解析与检索结果，仅改变搜索策略。A* 的 KG 验证次数接近 BFS 的一半以下；MCTS 以更少验证换取探索多样性，完全图搜索会略多调用。完整方法在此基础上增加单跳目标类型门控与低置信拒答。</p>`;
}

async function runInference(compare = false) {
  if (state.loading) return;
  const question = selectedQuestion();
  if (!question) {
    showError("请先输入问题，或从上方示例中选择一个。");
    return;
  }
  clearError();
  $("#comparison-panel").hidden = true;
  $("#insight-grid").hidden = true;
  setLoading(true, compare ? "正在运行五种搜索策略…" : "正在检索路径、验证证据…");
  try {
    if (compare) {
      const data = await fetchJSON("/api/infer_all", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, hop: currentHop(), method: "full" }),
      });
      if (data.error) throw new Error(data.error);
      state.lastComparison = data;
      const full = data.results?.full;
      if (!full) throw new Error("对比结果中没有完整方法输出。");
      full.llm_hint = data.llm_hint;
      renderResult(full);
      renderComparison(data);
    } else {
      const data = await fetchJSON("/api/infer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, hop: currentHop(), method: state.method }),
      });
      if (data.error) throw new Error(data.error);
      renderResult(data);
    }
  } catch (error) {
    showError(`推理失败：${error.message}`);
  } finally {
    setLoading(false);
  }
}

async function loadRandomQuestion() {
  try {
    clearError();
    const hop = currentHop() || 2;
    const data = await fetchJSON(`/api/random?hop=${hop}`);
    $("#question-input").value = data.question;
    setHop(data.hop);
    setActiveExample(null);
    $("#btn-run").focus();
  } catch (error) {
    showError(`抽题失败：${error.message}`);
  }
}

function accuracyRows() {
  const methods = ["bfs", "astar", "mcts", "full"];
  const colors = { bfs: "blue", astar: "teal", mcts: "amber", full: "teal" };
  return [1, 2, 3]
    .map((hop) => {
      const items = methods
        .map((method) => {
          const value = state.metrics?.main?.[String(hop)]?.[method]?.em ?? 0;
          return `<div class="bar-row">
            <span class="bar-label">${METHOD_LABEL[method]}</span>
            <span class="bar-track"><span class="bar-fill ${colors[method]}" style="width:${(value * 100).toFixed(1)}%"></span></span>
            <span class="bar-value">${(value * 100).toFixed(1)}%</span>
          </div>`;
        })
        .join("");
      return `<div class="bar-group-title">${HOP_LABEL[hop]} · EXACT MATCH</div>${items}`;
    })
    .join("");
}

function costRows() {
  const methods = ["bfs", "astar", "mcts", "full"];
  const colors = { bfs: "blue", astar: "teal", mcts: "amber", full: "teal" };
  const values = [];
  [1, 2, 3].forEach((hop) => {
    methods.forEach((method) => {
      values.push(Number(state.metrics?.main?.[String(hop)]?.[method]?.avg_reach_calls || 0));
    });
  });
  const max = Math.max(1, ...values);
  return [1, 2, 3]
    .map((hop) => {
      const items = methods
        .map((method) => {
          const value = Number(state.metrics?.main?.[String(hop)]?.[method]?.avg_reach_calls || 0);
          return `<div class="bar-row">
            <span class="bar-label">${METHOD_LABEL[method]}</span>
            <span class="bar-track"><span class="bar-fill ${colors[method]}" style="width:${((value / max) * 100).toFixed(1)}%"></span></span>
            <span class="bar-value">${value.toFixed(1)}</span>
          </div>`;
        })
        .join("");
      return `<div class="bar-group-title">${HOP_LABEL[hop]} · KG CHECKS / QUERY</div>${items}`;
    })
    .join("");
}

function mainTable() {
  const methods = ["bfs", "astar", "mcts", "full"];
  return `
    <table class="data-table">
      <thead><tr><th>方法</th><th class="metric">1-hop</th><th class="metric">2-hop</th><th class="metric">3-hop</th></tr></thead>
      <tbody>
        ${methods
          .map((method) => {
            const cells = [1, 2, 3]
              .map((hop) => {
                const item = state.metrics?.main?.[String(hop)]?.[method];
                return `<td class="metric">${percent(item?.em)} <span class="small-green">/ ${percent(item?.f1)}</span></td>`;
              })
              .join("");
            return `<tr class="${method === "full" ? "is-ours" : ""}"><td>${METHOD_LABEL[method]}</td>${cells}</tr>`;
          })
          .join("")}
      </tbody>
    </table>
    <p class="table-caption">EM / 微平均 F1；每跳随机抽取 500 条官方测试题。1-hop 的 EM 与 F1 差距主要来自同名翻拍片：图谱会返回更多同名作品，关系路径正确但答案集合更宽。</p>`;
}

function ablationTable() {
  const rows = [
    ["retrieval_only", "仅对比检索"],
    ["parser_only", "仅语义解析"],
    ["hand_weights", "手工权重"],
    ["ga_weights", "GA 优化权重"],
  ];
  return `
    <table class="data-table">
      <thead><tr><th>配置</th><th class="metric">1-hop</th><th class="metric">2-hop</th><th class="metric">3-hop</th></tr></thead>
      <tbody>
        ${rows
          .map(
            ([key, label]) => `<tr class="${key === "ga_weights" ? "is-ours" : ""}">
              <td>${label}</td>
              ${[1, 2, 3]
                .map((hop) => `<td class="metric">${percent(state.metrics?.ablation?.[key]?.by_hop?.[String(hop)]?.em)}</td>`)
                .join("")}
            </tr>`
          )
          .join("")}
      </tbody>
    </table>
    <p class="table-caption">所有消融都固定为 BFS 排序，以隔离排序函数的影响。GA 在开发集上把 EM 从 96.9% 提升到 97.9%，测试集上主要体现在 3-hop。</p>`;
}

function renderGAChart() {
  const box = $("#ga-chart");
  const ga = state.ga || {};
  const trace = Array.isArray(ga.trace) ? ga.trace : [];
  if (!trace.length) {
    box.innerHTML = `<p class="insight-note">暂无 GA 轨迹数据。</p>`;
    return;
  }
  const best = trace.map((row) => Number(row.best_fitness || 0));
  const mean = trace.map((row) => Number(row.mean_fitness ?? row.best_fitness ?? 0));
  const min = Math.min(...best, ...mean) - 0.005;
  const max = Math.max(...best, ...mean) + 0.005;
  const width = 560;
  const height = 170;
  const left = 36;
  const right = 16;
  const top = 14;
  const bottom = 24;
  const x = (index) => left + (index / Math.max(1, trace.length - 1)) * (width - left - right);
  const y = (value) => height - bottom - ((value - min) / (max - min || 1)) * (height - top - bottom);
  const pathFor = (values) => values.map((value, index) => `${index === 0 ? "M" : "L"} ${x(index).toFixed(1)} ${y(value).toFixed(1)}`).join(" ");
  const dots = (values, color) =>
    values
      .map((value, index) => `<circle cx="${x(index).toFixed(1)}" cy="${y(value).toFixed(1)}" r="2.6" fill="${color}" />`)
      .join("");
  const gridLines = [0, 0.25, 0.5, 0.75, 1]
    .map((ratio) => {
      const yy = top + ratio * (height - top - bottom);
      const value = max - ratio * (max - min);
      return `<line x1="${left}" y1="${yy}" x2="${width - right}" y2="${yy}" stroke="#e8f0f7" stroke-width="1"/>
        <text x="4" y="${yy + 3}" fill="#9aacbd" font-size="8" font-family="monospace">${value.toFixed(3)}</text>`;
    })
    .join("");
  box.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="GA 适应度收敛曲线">
      ${gridLines}
      <line x1="${left}" y1="${height - bottom}" x2="${width - right}" y2="${height - bottom}" stroke="#d6e3ee"/>
      <line x1="${left}" y1="${top}" x2="${left}" y2="${height - bottom}" stroke="#d6e3ee"/>
      <path d="${pathFor(mean)}" fill="none" stroke="#e99b19" stroke-width="2" stroke-dasharray="5 4" opacity="0.85"/>
      <path d="${pathFor(best)}" fill="none" stroke="#0f766e" stroke-width="2.6" stroke-linejoin="round"/>
      ${dots(best, "#0f766e")}
      <text x="${left}" y="${height - 7}" fill="#93a5b6" font-size="8" font-family="monospace">gen 0</text>
      <text x="${width - right - 36}" y="${height - 7}" fill="#93a5b6" font-size="8" font-family="monospace">gen ${trace.length - 1}</text>
    </svg>
    <div class="ga-legend"><span><i class="legend-best"></i>最优个体</span><span><i class="legend-mean"></i>种群均值</span></div>
    <div class="ga-footer">
      ${Object.entries(ga.weights || {})
        .map(([key, value]) => `<span class="ga-weight">${escapeHTML(key)} <strong>${Number(value).toFixed(2)}</strong></span>`)
        .join("")}
    </div>`;
  $("#ga-weights-label").textContent = `dev EM ${percent(ga.best?.em)}`;
}

function renderRobustness() {
  const heldout = state.metrics?.heldout || {};
  const abstention = state.metrics?.abstention || {};
  $("#robustness").innerHTML = `
    <div class="robust-row"><span>未见模板 · 1-hop EM</span><strong class="green">${percent(heldout["1"]?.full?.em)}</strong></div>
    <div class="robust-row"><span>未见模板 · 2-hop EM</span><strong class="green">${percent(heldout["2"]?.full?.em)}</strong></div>
    <div class="robust-row"><span>未见模板 · 3-hop EM</span><strong class="green">${percent(heldout["3"]?.full?.em)}</strong></div>
    <div class="robust-row"><span>未知实体拒答率</span><strong class="amber">${percent(abstention.unknown_entity?.abstention_rate)}</strong></div>
    <div class="robust-row"><span>单跳无证据拒答率</span><strong class="amber">${percent(abstention.unsupported_attribute_1hop?.abstention_rate)}</strong></div>
    <p class="table-caption">模板留出使用训练集中未进入 few-shot 模板的测试题。2/3-hop 的高分说明系统已覆盖这些模板化问法，不代表开放域推理能力。</p>`;
}

function renderDashboard() {
  const empty = $("#dashboard-empty");
  const content = $("#dashboard-content");
  if (!state.metrics || !state.metrics.main) {
    content.hidden = true;
    empty.hidden = false;
    empty.innerHTML = `还没有实验指标。运行 <code>python scripts/run_experiments.py --per-hop 500</code> 后会生成 <code>artifacts/metrics.json</code>，刷新本页即可。`;
    return;
  }
  empty.hidden = true;
  content.hidden = false;

  const main = state.metrics.main;
  const avgCostReduction =
    [1, 2, 3].reduce((sum, hop) => {
      const bfs = Number(main[String(hop)]?.bfs?.avg_reach_calls || 0);
      const astar = Number(main[String(hop)]?.astar?.avg_reach_calls || 0);
      return sum + (bfs ? 1 - astar / bfs : 0);
    }, 0) / 3;

  $("#kpi-row").innerHTML = `
    <div class="kpi dark"><span>FULL · 1-HOP</span><strong>${percent(main["1"]?.full?.em)}</strong><small>EM · 500 sampled questions</small></div>
    <div class="kpi"><span>FULL · 2-HOP</span><strong>${percent(main["2"]?.full?.em)}</strong><small>EM · 500 sampled questions</small></div>
    <div class="kpi"><span>FULL · 3-HOP</span><strong>${percent(main["3"]?.full?.em)}</strong><small>EM · 500 sampled questions</small></div>
    <div class="kpi"><span>A* PATH VERIFICATION</span><strong>−${(avgCostReduction * 100).toFixed(0)}%</strong><small>average reduction vs BFS</small></div>`;

  $("#accuracy-bars").innerHTML = accuracyRows();
  $("#cost-bars").innerHTML = costRows();
  $("#main-table").innerHTML = mainTable();
  $("#ablation-table").innerHTML = ablationTable();
  renderGAChart();
  renderRobustness();
}

function renderHealth() {
  const health = state.health || {};
  const kb = health.kb || {};
  if ($("#hero-entities")) $("#hero-entities").textContent = formatNumber(kb.entities);
  if ($("#hero-triples")) $("#hero-triples").textContent = formatNumber(kb.triples);
  if ($("#hero-relations")) $("#hero-relations").textContent = formatNumber(kb.relations);
  if ($("#hero-paths")) $("#hero-paths").textContent = formatNumber(health.paths);
  if ($("#hero-fewshot")) $("#hero-fewshot").textContent = formatNumber(health.fewshot);
  if ($("#top-status")) $("#top-status").textContent = "本地服务就绪";
  const llm = health.llm || {};
  if ($("#arch-llm-status")) {
    $("#arch-llm-status").textContent = llm.available
      ? `已连接 ${llm.provider}`
      : llm.cache_size
        ? `离线缓存（${llm.cache_size} 条）`
        : "未配置 · 离线解析器";
  }
  if ($("#arch-llm-hint")) {
    $("#arch-llm-hint").textContent = llm.available
      ? "实时 LLM 语义计划可启用"
      : "支持 OpenAI 兼容接口与本地 llama.cpp";
  }
  $("#about-dataset").innerHTML = `
    <div class="fact-row"><span>实体数量</span><strong>${formatNumber(kb.entities)}</strong></div>
    <div class="fact-row"><span>三元组数量</span><strong>${formatNumber(kb.triples)}</strong></div>
    <div class="fact-row"><span>关系种类</span><strong>${formatNumber(kb.relations)}</strong></div>
    <div class="fact-row"><span>路径模式</span><strong>${formatNumber(health.paths)}</strong></div>
    <div class="fact-row"><span>少样本示例</span><strong>${formatNumber(health.fewshot)}</strong></div>
    <div class="fact-row"><span>测试集规模（1/2/3-hop）</span><strong>${(kb.test_sizes?.["1-hop"] || 0).toLocaleString()} / ${(kb.test_sizes?.["2-hop"] || 0).toLocaleString()} / ${(kb.test_sizes?.["3-hop"] || 0).toLocaleString()}</strong></div>`;
}

async function init() {
  bindEvents();
  const initialView = location.hash.replace("#", "") || "workspace";
  switchView(initialView);
  try {
    const [health, examples, metrics, ga] = await Promise.all([
      fetchJSON("/api/health"),
      fetchJSON("/api/examples"),
      fetchJSON("/api/metrics").catch(() => ({})),
      fetchJSON("/api/ga").catch(() => ({})),
    ]);
    state.health = health;
    state.examples = examples;
    state.metrics = metrics;
    state.ga = ga;
    renderHealth();
    renderExamples();
    renderDashboard();
    const preferred = state.examples.find((item) => item.hop === 3) || state.examples[0];
    if (preferred) loadExample(preferred);
    const params = new URLSearchParams(location.search);
    const requestedId = params.get("example");
    if (requestedId) {
      const requested = state.examples.find((item) => item.id === requestedId);
      if (requested) loadExample(requested);
    }
    window.scrollTo({ top: 0, behavior: "instant" });
    if (params.get("run") === "1") {
      setTimeout(() => runInference(false), 120);
    }
  } catch (error) {
    showError(`启动失败：${error.message}`);
    $("#top-status").textContent = "服务异常";
  }
}

function bindEvents() {
  $$(".nav-item").forEach((button) => {
    button.addEventListener("click", () => switchView(button.dataset.view));
  });
  $$("[data-view-link]").forEach((link) => {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      switchView(link.dataset.viewLink);
    });
  });
  $$("#hop-segment button").forEach((button) => {
    button.addEventListener("click", () => setHop(button.dataset.hop));
  });
  $$("#method-segment button").forEach((button) => {
    button.addEventListener("click", () => setMethod(button.dataset.method));
  });
  $("#btn-run").addEventListener("click", () => runInference(false));
  $("#btn-compare").addEventListener("click", () => runInference(true));
  $("#btn-random").addEventListener("click", loadRandomQuestion);
  $("#question-input").addEventListener("input", () => setActiveExample(null));
  $("#question-input").addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      runInference(false);
    }
  });
  window.addEventListener("hashchange", () => {
    const view = location.hash.replace("#", "") || "workspace";
    if (view !== state.view) switchView(view);
  });
}

document.addEventListener("DOMContentLoaded", init);
