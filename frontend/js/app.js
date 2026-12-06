(() => {
  "use strict";

  const PAGE_SIZE = 50;
  const REPORT_PAGE_SIZE = 40;
  const COLORS = {
    main: "#ff9a67",
    single: "#d3a6ff",
    contact: "#60c9e8",
    selectedA: "#ffe08a",
    selectedB: "#ff6d8a",
    projection: "#f7e7a1",
  };
  const SCALE_DEFAULTS = {
    acik_ocak_galeri: {
      "limit-same": 6,
      "limit-nearest": 15,
      "limit-strike": 20,
      "limit-dip": 20,
      "limit-band": 20,
      "limit-far": 40,
    },
    standart_saha: {
      "limit-same": 15,
      "limit-nearest": 40,
      "limit-strike": 25,
      "limit-dip": 25,
      "limit-band": 40,
      "limit-far": 80,
    },
  };
  const state = {
    data: null,
    report: null,
    selectedKey: null,
    focusFeatureId: null,
    candidateLimit: PAGE_SIZE,
    reportLimit: REPORT_PAGE_SIZE,
    savingReview: false,
    savingContact: false,
    modelMeshes: null,
    showModelMeshes: false,
    buildingModel: false,
    levelClipped: false,
    levelTimer: 0,
    limitRunning: false,
    limitPending: false,
    contactContinuations: [],
    view3d: false,
    customLimits: false,
    isolateId: null,
    inspectId: null,
    retryAction: null,
    sceneClickBound: false,
  };
  const element = (id) => document.getElementById(id);
  const scene = element("scene");

  function setStatus(message, isError = false) {
    const status = element("status");
    status.textContent = message;
    status.classList.toggle("error", isError);
    if (!isError) {
      const alert = element("connection-alert");
      if (alert) {
        alert.hidden = true;
      }
    }
  }

  function connectionFailure() {
    const error = new Error("Sunucu bağlantısı kurulamadı");
    error.connection = true;
    return error;
  }

  function noteConnectionFailure(error, retry) {
    if (!error || !error.connection) {
      return false;
    }
    state.retryAction = retry;
    const alert = element("connection-alert");
    if (alert) {
      alert.hidden = false;
    }
    const status = element("status");
    status.textContent = "Sunucu bağlantısı kurulamadı";
    status.classList.remove("error");
    return true;
  }

  async function requestJson(path, options) {
    let response;
    try {
      response = await fetch(path, options);
    } catch (error) {
      throw connectionFailure();
    }
    let payload;
    try {
      payload = await response.json();
    } catch (error) {
      throw new Error(`Sunucu ${path} için geçerli JSON döndürmedi.`);
    }
    if (!response.ok) {
      throw new Error(payload.error || `${path} isteği başarısız (${response.status}).`);
    }
    return payload;
  }

  function features() {
    return state.data ? state.data.features : [];
  }

  function featureById(id) {
    return features().find((feature) => feature.id === id);
  }

  function candidateKind() {
    return element("candidate-kind").value;
  }

  function candidatesForKind(kind = candidateKind()) {
    if (!state.data) {
      return [];
    }
    return kind === "fault_contact"
      ? state.data.fault_contact_candidates
      : state.data.fault_candidates;
  }

  function isAutoMerged(candidate) {
    return candidate.relation_status === "AUTO_MERGED" || candidate.automatic_relation === true;
  }

  function faultChains(candidates) {
    const groups = new Map();
    for (const candidate of candidates) {
      if (isAutoMerged(candidate)) {
        continue;
      }
      const chainId = candidate.chain_id || `pair:${candidate.fault_a}::${candidate.fault_b}`;
      if (!groups.has(chainId)) {
        groups.set(chainId, []);
      }
      groups.get(chainId).push(candidate);
    }
    return [...groups.values()].map((pairs) => {
      const memberIds = [...new Set(
        pairs.flatMap((pair) => pair.chain_member_ids || [pair.fault_a, pair.fault_b]),
      )];
      const tier = pairs
        .slice()
        .sort(
          (first, second) =>
            priorityInfo(first.priority_tier).rank - priorityInfo(second.priority_tier).rank,
        )[0].priority_tier;
      const chainId = pairs[0].chain_id || `pair:${pairs[0].fault_a}::${pairs[0].fault_b}`;
      const accepted = pairs.every((pair) => pair.latest_review?.decision === "accept");
      return {
        chain_id: chainId,
        candidate_id: chainId,
        member_ids: memberIds,
        pairs,
        pair_ids: pairs.map(
          (pair) => pair.candidate_id || `${pair.fault_a}::${pair.fault_b}`,
        ),
        priority_tier: tier,
        latest_review: accepted ? { decision: "accept" } : null,
        fault_a: memberIds[0],
        fault_b: memberIds[memberIds.length - 1],
      };
    });
  }

  function selectedMemberIds(candidate) {
    if (!candidate) {
      return [];
    }
    if (candidate.member_ids) {
      return candidate.member_ids;
    }
    if (candidate.fault_a) {
      return [candidate.fault_a, candidate.fault_b].filter(Boolean);
    }
    return [candidate.fault_id, candidate.contact_id].filter(Boolean);
  }

  function selectedCandidate() {
    if (!state.selectedKey) {
      return null;
    }
    const kind = state.selectedKey.startsWith("fault_contact:")
      ? "fault_contact"
      : "fault_fault";
    const candidateId = state.selectedKey.slice(kind.length + 1);
    if (kind === "fault_fault") {
      return faultChains(candidatesForKind(kind)).find(
        (chain) => chain.candidate_id === candidateId,
      ) || null;
    }
    return candidatesForKind(kind).find(
      (candidate) => candidate.candidate_id === candidateId,
    ) || null;
  }

  function featureCategory(feature) {
    if (feature.type === "Contact") {
      return "contact";
    }
    return feature.attributes && (feature.attributes.is_single_trace || feature.layer === "FAY_TEKIL")
      ? "single"
      : "main";
  }

  function centroid(points) {
    return [0, 1, 2].map(
      (axis) => points.reduce((sum, point) => sum + point[axis], 0) / points.length,
    );
  }

  function elevationRange(feature) {
    if (Number.isFinite(feature.z_min) && Number.isFinite(feature.z_max)) {
      return [feature.z_min, feature.z_max];
    }
    const zValues = feature.geometry.points.map((point) => point[2]);
    return [Math.min(...zValues), Math.max(...zValues)];
  }

  function featureLabel(feature) {
    return feature.attributes.field_code || feature.id;
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (character) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[character]);
  }

  function categoryEnabled(category) {
    if (category === "main") {
      return element("show-main-faults").checked;
    }
    if (category === "single") {
      return element("show-single-traces").checked;
    }
    return element("show-contacts").checked;
  }

  function readMeters(id) {
    const raw = element(id).value.trim();
    if (raw === "") {
      return null;
    }
    const value = Number(raw);
    return Number.isFinite(value) ? value : null;
  }

  function levelCorridor() {
    const center = readMeters("level-center");
    if (center === null) {
      return null;
    }
    const below = Math.max(0, readMeters("level-tolerance") ?? 6);
    return { zmin: center - below, zmax: center + below };
  }

  function formatMeters(value) {
    return String(Math.round(value * 100) / 100);
  }

  function refreshLevelWindow() {
    const corridor = levelCorridor();
    const label = element("level-window");
    if (!label) {
      return;
    }
    label.textContent = corridor
      ? `${formatMeters(corridor.zmin)} – ${formatMeters(corridor.zmax)} m`
      : "Tüm kotlar";
  }

  function featureVisible(feature) {
    if (state.isolateId) {
      return feature.id === state.isolateId;
    }
    if (!categoryEnabled(featureCategory(feature))) {
      return false;
    }
    const corridor = levelCorridor();
    if (!corridor) {
      return true;
    }
    const [minimum, maximum] = elevationRange(feature);
    return maximum >= corridor.zmin && minimum <= corridor.zmax;
  }

  function clipPolylineToZ(points, zmin, zmax) {
    const inside = (elevation) => elevation >= zmin && elevation <= zmax;
    const lerp = (start, end, elevation) => {
      const span = end[2] - start[2];
      const ratio = span === 0 ? 0 : (elevation - start[2]) / span;
      return [
        start[0] + (end[0] - start[0]) * ratio,
        start[1] + (end[1] - start[1]) * ratio,
        elevation,
      ];
    };
    if (points.length < 2) {
      return points.filter((point) => inside(point[2]));
    }
    const output = [];
    let drawing = false;
    const move = (point) => {
      if (!drawing) {
        if (output.length) {
          output.push(null);
        }
        drawing = true;
      }
      const last = output[output.length - 1];
      if (
        last &&
        last[0] === point[0] &&
        last[1] === point[1] &&
        last[2] === point[2]
      ) {
        return;
      }
      output.push(point);
    };
    for (let index = 0; index < points.length - 1; index += 1) {
      const start = points[index];
      const end = points[index + 1];
      const crossings = [];
      if (start[2] !== end[2]) {
        for (const plane of [zmin, zmax]) {
          if ((start[2] - plane) * (end[2] - plane) < 0) {
            crossings.push(lerp(start, end, plane));
          }
        }
        crossings.sort(
          (left, right) => Math.abs(left[2] - start[2]) - Math.abs(right[2] - start[2]),
        );
      }
      const sequence = [start, ...crossings, end];
      for (let step = 0; step < sequence.length - 1; step += 1) {
        const from = sequence[step];
        const to = sequence[step + 1];
        if (inside((from[2] + to[2]) / 2)) {
          move(from);
          move(to);
        } else {
          drawing = false;
        }
      }
    }
    return output;
  }

  function traceForFeature(feature, color, width, name, showLegend) {
    const corridor = levelCorridor();
    const points = corridor
      ? clipPolylineToZ(feature.geometry.points, corridor.zmin, corridor.zmax)
      : feature.geometry.points;
    if (!points.length) {
      return null;
    }
    return {
      type: "scatter3d",
      mode: "lines",
      x: points.map((point) => (point ? point[0] : null)),
      y: points.map((point) => (point ? point[1] : null)),
      z: points.map((point) => (point ? point[2] : null)),
      name,
      legendgroup: featureCategory(feature),
      showlegend: showLegend,
      line: { color, width },
      hovertemplate:
        `<b>${escapeHtml(featureLabel(feature))}</b> · ${escapeHtml(feature.layer)}` +
        "<br>E: %{x:.2f} m<br>N: %{y:.2f} m<br>RL: %{z:.2f} m<extra></extra>",
      meta: { featureId: feature.id },
    };
  }

  function planeNormal(feature) {
    const attributes = feature.attributes;
    const dip = Number(attributes.dip);
    const dipDirection = Number(attributes.dip_direction);
    if (
      attributes.orientation_status !== "computed_unvalidated" ||
      !Number.isFinite(dip) ||
      !Number.isFinite(dipDirection)
    ) {
      return null;
    }
    const dipRadians = (dip * Math.PI) / 180;
    const directionRadians = (dipDirection * Math.PI) / 180;
    return [
      Math.sin(dipRadians) * Math.sin(directionRadians),
      Math.sin(dipRadians) * Math.cos(directionRadians),
      Math.cos(dipRadians),
    ];
  }

  function projectionConnection(candidate) {
    const first = featureById(candidate.fault_a);
    const second = featureById(candidate.fault_b);
    if (!first || !second) {
      return null;
    }
    const evidence = candidate.continuation_evidence || {};
    const firstDistance = evidence.plane_a_to_centroid_b_distance_m;
    const secondDistance = evidence.plane_b_to_centroid_a_distance_m;
    const projectFirstOntoSecond =
      Number.isFinite(secondDistance) &&
      (!Number.isFinite(firstDistance) || secondDistance < firstDistance);
    const planeFeature = projectFirstOntoSecond ? second : first;
    const targetFeature = projectFirstOntoSecond ? first : second;
    const normal = planeNormal(planeFeature);
    if (!normal) {
      return null;
    }
    const planeCenter = centroid(planeFeature.geometry.points);
    const targetCenter = centroid(targetFeature.geometry.points);
    const signedDistance = targetCenter.reduce(
      (sum, value, axis) => sum + (value - planeCenter[axis]) * normal[axis],
      0,
    );
    const foot = targetCenter.map(
      (value, axis) => value - signedDistance * normal[axis],
    );
    return {
      planeCenter,
      targetCenter,
      foot,
      planeFeature,
      targetFeature,
    };
  }

  function selectionTraces(candidate) {
    if (!candidate || candidateKind() !== "fault_fault") {
      return [];
    }
    const first = featureById(candidate.fault_a);
    const second = featureById(candidate.fault_b);
    if (!first || !second) {
      return [];
    }
    const members = selectedMemberIds(candidate)
      .map((id) => featureById(id))
      .filter(Boolean);
    if (!state.view3d) {
      return members.map((feature) => ({
        type: "scattergl",
        mode: "lines",
        x: feature.geometry.points.map((point) => point[0]),
        y: feature.geometry.points.map((point) => point[1]),
        name: `Fay zinciri ${feature.id}`,
        line: { color: COLORS.selectedA, width: 3 },
        hoverinfo: "name",
      }));
    }
    const centers = members.map((feature) => centroid(feature.geometry.points));
    const traces = [
      {
        type: "scatter3d",
        mode: "markers+text",
        x: centers.map((center) => center[0]),
        y: centers.map((center) => center[1]),
        z: centers.map((center) => center[2]),
        text: members.map((feature) => featureLabel(feature)),
        textposition: "top center",
        name: "Seçili zincir",
        showlegend: true,
        marker: {
          size: 7,
          color: COLORS.selectedA,
          line: { color: "#10191d", width: 1 },
        },
        hovertemplate: "<b>%{text} centroid</b><br>RL: %{z:.2f} m<extra></extra>",
      },
    ];
    const connection = projectionConnection(candidate);
    if (connection) {
      traces.push(
        {
          type: "scatter3d",
          mode: "lines",
          x: [
            connection.planeCenter[0],
            connection.foot[0],
            connection.targetCenter[0],
          ],
          y: [
            connection.planeCenter[1],
            connection.foot[1],
            connection.targetCenter[1],
          ],
          z: [
            connection.planeCenter[2],
            connection.foot[2],
            connection.targetCenter[2],
          ],
          name: "Düzlem izdüşüm bağlantısı",
          line: { color: COLORS.projection, width: 5, dash: "dash" },
          hovertemplate: "Düzlem izdüşüm bağlantısı<extra></extra>",
        },
        {
          type: "scatter3d",
          mode: "markers",
          x: [connection.foot[0]],
          y: [connection.foot[1]],
          z: [connection.foot[2]],
          name: "Dik izdüşüm noktası",
          marker: {
            size: 5,
            symbol: "diamond",
            color: COLORS.projection,
          },
          hovertemplate: "<b>Dik izdüşüm noktası</b><br>RL: %{z:.2f} m<extra></extra>",
        },
      );
    }
    return traces;
  }

  function modelSurfaceTraces() {
    if (!state.showModelMeshes || !state.modelMeshes) {
      return [];
    }
    return (state.modelMeshes.meshes || []).flatMap((mesh) => {
      if (state.isolateId && mesh.feature_name !== state.isolateId) {
        return [];
      }
      const opacity = mesh.kind === "fault" ? surfaceOpacity("fault-opacity") : surfaceOpacity("contact-opacity");
      return [{
        type: "mesh3d",
        x: mesh.x,
        y: mesh.y,
        z: mesh.z,
        i: mesh.i,
        j: mesh.j,
        k: mesh.k,
        name: `${mesh.kind === "fault" ? "Fay yüzeyi" : "Kontak yüzeyi"} ${mesh.feature_name}`,
        legendgroup: "model-surface",
        color: mesh.kind === "fault" ? COLORS.main : COLORS.contact,
        opacity,
        flatshading: true,
        hoverinfo: "name",
        meta: { featureId: mesh.feature_name },
      }];
    });
  }

  function surfaceOpacity(id) {
    const control = element(id);
    const percent = control ? Number(control.value) : 35;
    if (!Number.isFinite(percent)) {
      return 0.35;
    }
    return Math.min(1, Math.max(0, percent / 100));
  }

  function sceneRoi() {
    const corridor = levelCorridor();
    if (!corridor) {
      return null;
    }
    const points = features()
      .filter(featureVisible)
      .flatMap((feature) => feature.geometry?.points || []);
    if (!points.length || corridor.zmin > corridor.zmax) {
      return null;
    }
    const xs = points.map((point) => point[0]);
    const ys = points.map((point) => point[1]);
    return [
      Math.min(...xs),
      Math.min(...ys),
      corridor.zmin,
      Math.max(...xs),
      Math.max(...ys),
      corridor.zmax,
    ];
  }

  async function buildModelSurfaces() {
    if (state.buildingModel) {
      return;
    }
    if (!levelCorridor()) {
      setStatus("3B yüzey için hedef kot girin. Yalnızca o kot aralığı modellenir.", true);
      return;
    }
    state.view3d = true;
    const toggle = element("view-3d");
    if (toggle) {
      toggle.checked = true;
    }
    const label = element("view-3d-label");
    if (label) {
      label.textContent = "Açık";
    }
    state.buildingModel = true;
    const button = element("build-model");
    if (button) {
      button.disabled = true;
    }
    setStatus("3B yüzeyler üretiliyor…");
    try {
      const roi = sceneRoi();
      const summary = await requestJson("/api/model/build", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(roi ? { roi_bbox: roi } : {}),
      });
      state.modelMeshes = await requestJson("/api/model/meshes");
      state.showModelMeshes = true;
      await renderScene();
      const grouped = summary.input_fault_count > summary.modeled_fault_count
        ? ` Uçları çakışan izler birleştirildi. Yüzey: en uzun ${summary.modeled_fault_count} / ${summary.input_fault_count} fay.`
        : "";
      setStatus(
        `3B yüzeyler hazır: ${summary.mesh_count} mesh · ` +
        `${summary.intersection_count} fay–kontak kesişimi.${grouped}`,
      );
    } catch (error) {
      if (!noteConnectionFailure(error, buildModelSurfaces)) {
        setStatus(`3B yüzeyler üretilemedi: ${error.message}`, true);
      }
    } finally {
      state.buildingModel = false;
      if (button) {
        button.disabled = false;
      }
    }
  }

  function sceneLayout() {
    return {
      autosize: true,
      paper_bgcolor: "#111b1f",
      plot_bgcolor: "#111b1f",
      font: { color: "#dce8e7", family: "Segoe UI, Arial, sans-serif" },
      margin: { l: 0, r: 0, t: 10, b: 0 },
      legend: {
        orientation: "h",
        x: 0.02,
        y: 0.99,
        bgcolor: "rgba(17, 27, 31, 0.78)",
        groupclick: "togglegroup",
      },
      scene: {
        aspectmode: "data",
        bgcolor: "#111b1f",
        xaxis: {
          title: "Easting (m)",
          backgroundcolor: "#152226",
          gridcolor: "#34474a",
          zerolinecolor: "#526568",
        },
        yaxis: {
          title: "Northing (m)",
          backgroundcolor: "#152226",
          gridcolor: "#34474a",
          zerolinecolor: "#526568",
        },
        zaxis: {
          title: "+Kot / RL (m)",
          backgroundcolor: "#152226",
          gridcolor: "#34474a",
          zerolinecolor: "#526568",
        },
      },
      uirevision: "geology-scene",
    };
  }

  function planLayout() {
    return {
      autosize: true,
      paper_bgcolor: "#111b1f",
      plot_bgcolor: "#111b1f",
      font: { color: "#dce8e7", family: "Segoe UI, Arial, sans-serif" },
      margin: { l: 48, r: 16, t: 28, b: 40 },
      legend: { orientation: "h", x: 0, y: 1.12 },
      xaxis: {
        title: "Easting (m)",
        color: "#dce8e7",
        gridcolor: "#34474a",
        zerolinecolor: "#526568",
        scaleanchor: "y",
        scaleratio: 1,
      },
      yaxis: {
        title: "Northing (m)",
        color: "#dce8e7",
        gridcolor: "#34474a",
        zerolinecolor: "#526568",
      },
      uirevision: "geology-plan",
    };
  }

  function appendPlanPoints(bucket, points) {
    const drawable = points.filter((point) => point);
    if (drawable.length < 2) {
      return;
    }
    if (bucket.x.length) {
      bucket.x.push(null);
      bucket.y.push(null);
    }
    for (const point of points) {
      if (!point) {
        if (bucket.x.length && bucket.x[bucket.x.length - 1] !== null) {
          bucket.x.push(null);
          bucket.y.push(null);
        }
        continue;
      }
      bucket.x.push(point[0]);
      bucket.y.push(point[1]);
    }
  }

  function planTraces(visible) {
    const corridor = levelCorridor();
    const groups = {
      main: { x: [], y: [], name: "Ana Faylar", color: COLORS.main },
      single: { x: [], y: [], name: "Tekil İzler", color: COLORS.single },
      contact: { x: [], y: [], name: "Kontaklar", color: COLORS.contact },
    };
    for (const feature of visible) {
      const points = corridor
        ? clipPolylineToZ(feature.geometry.points, corridor.zmin, corridor.zmax)
        : feature.geometry.points;
      appendPlanPoints(groups[featureCategory(feature)], points);
    }
    return Object.values(groups)
      .filter((group) => group.x.some((value) => value !== null))
      .map((group) => ({
        type: "scattergl",
        mode: "lines",
        x: group.x,
        y: group.y,
        name: group.name,
        line: { color: group.color, width: 1.5 },
        hoverinfo: "name",
      }));
  }

  async function renderScene() {
    if (!state.data || !window.Plotly) {
      return;
    }
    const visible = features().filter(featureVisible);
    const selected = selectedCandidate();
    let traces;
    if (state.view3d) {
      const legendSeen = new Set();
      const selectedIds = selected && candidateKind() === "fault_fault"
        ? selectedMemberIds(selected)
        : [];
      traces = visible.flatMap((feature) => {
        const category = featureCategory(feature);
        const isSelected = selectedIds.includes(feature.id);
        const name = category === "main"
          ? `Ana Faylar (${element("main-fault-count").textContent})`
          : category === "single"
            ? `Tekil İzler (${element("single-trace-count").textContent})`
            : `Kontaklar (${element("contact-count").textContent})`;
        const color = isSelected ? COLORS.selectedA : COLORS[category];
        const trace = traceForFeature(
          feature,
          color,
          isSelected ? 5 : 2.5,
          name,
          !legendSeen.has(category),
        );
        if (!trace) {
          return [];
        }
        legendSeen.add(category);
        return [trace];
      });
      traces.push(...modelSurfaceTraces());
    } else {
      traces = planTraces(visible);
    }
    traces.push(...limitTraces());
    if (!state.isolateId) {
      traces.push(...selectionTraces(selected));
    }
    traces.push(...focusTraces(focusedFeature()));

    try {
      await window.Plotly.react(
        scene,
        traces,
        state.view3d ? sceneLayout() : planLayout(),
        {
          responsive: true,
          displaylogo: false,
          modeBarButtonsToRemove: ["toImage"],
        },
      );
      if (
        state.view3d &&
        state.selectedKey &&
        candidateKind() === "fault_fault" &&
        !state.focusFeatureId
      ) {
        focusSelectedCandidate();
      }
      if (state.view3d) {
        await applyLevelRange();
      }
      const focused = focusedFeature();
      if (focused) {
        frameFeature(focused);
      }
      bindSceneClick();
    } catch (error) {
      setStatus(`Sahne çizilemedi: ${error.message}`, true);
    }
  }

  async function applyLevelRange() {
    if (!state.view3d || !window.Plotly) {
      return;
    }
    const corridor = levelCorridor();
    if (corridor) {
      state.levelClipped = true;
      const span = corridor.zmax - corridor.zmin;
      const pad = span === 0 ? 0.5 : Math.max(span * 0.08, 0.25);
      await window.Plotly.relayout(scene, {
        "scene.zaxis.autorange": false,
        "scene.zaxis.range": [corridor.zmin - pad, corridor.zmax + pad],
      });
      return;
    }
    if (!state.levelClipped) {
      return;
    }
    state.levelClipped = false;
    if (state.selectedKey && candidateKind() === "fault_fault") {
      focusSelectedCandidate();
      return;
    }
    await window.Plotly.relayout(scene, { "scene.zaxis.autorange": true });
  }

  function focusedFeature() {
    if (!state.focusFeatureId) {
      return null;
    }
    return featureById(state.focusFeatureId);
  }

  function polylineLength(points) {
    let length = 0;
    for (let index = 1; index < points.length; index += 1) {
      const start = points[index - 1];
      const end = points[index];
      length += Math.hypot(end[0] - start[0], end[1] - start[1], end[2] - start[2]);
    }
    return length;
  }

  function featurePlace(feature) {
    const points = feature.geometry.points;
    const center = centroid(points);
    const [minimum, maximum] = elevationRange(feature);
    return {
      center,
      minimum,
      maximum,
      length: polylineLength(points),
    };
  }

  function featurePlaceText(feature) {
    const place = featurePlace(feature);
    return (
      `${feature.id} · ${feature.layer}: ` +
      `E ${formatNumber(place.center[0])} m, ` +
      `N ${formatNumber(place.center[1])} m, ` +
      `kot ${formatNumber(place.minimum)}–${formatNumber(place.maximum)} m, ` +
      `uzunluk ${formatNumber(place.length)} m.`
    );
  }

  function frameFeature(feature) {
    const points = feature.geometry.points;
    if (!points.length) {
      return;
    }
    const ranges = [0, 1, 2].map((axis) => {
      const values = points.map((point) => point[axis]);
      const minimum = Math.min(...values);
      const maximum = Math.max(...values);
      const padding = Math.max((maximum - minimum) * 0.35, axis === 2 ? 4 : 25);
      return [minimum - padding, maximum + padding];
    });
    if (!state.view3d) {
      window.Plotly.relayout(scene, {
        "xaxis.range": ranges[0],
        "yaxis.range": ranges[1],
      });
      return;
    }
    window.Plotly.relayout(scene, {
      "scene.xaxis.range": ranges[0],
      "scene.yaxis.range": ranges[1],
      "scene.zaxis.range": ranges[2],
    });
  }

  function focusTraces(feature) {
    if (!feature || !feature.geometry.points.length) {
      return [];
    }
    const points = feature.geometry.points;
    const place = featurePlace(feature);
    const label = `${feature.id} · ${feature.layer}`;
    if (!state.view3d) {
      return [
        {
          type: "scattergl",
          mode: "lines+markers",
          x: points.map((point) => point[0]),
          y: points.map((point) => point[1]),
          name: label,
          line: { color: COLORS.selectedA, width: 4 },
          marker: { size: 9, color: COLORS.selectedA },
          hovertemplate:
            `<b>${escapeHtml(label)}</b><br>` +
            `E: %{x:.2f} m<br>N: %{y:.2f} m<br>` +
            `Kot: ${formatNumber(place.minimum)}–${formatNumber(place.maximum)} m` +
            "<extra></extra>",
        },
        {
          type: "scattergl",
          mode: "text",
          x: [place.center[0]],
          y: [place.center[1]],
          text: [label],
          textposition: "top center",
          textfont: { color: COLORS.selectedA, size: 13 },
          name: "Seçili kontak",
          showlegend: false,
          hoverinfo: "skip",
        },
      ];
    }
    return [
      {
        type: "scatter3d",
        mode: "lines+markers+text",
        x: points.map((point) => point[0]),
        y: points.map((point) => point[1]),
        z: points.map((point) => point[2]),
        text: points.map(() => ""),
        name: label,
        showlegend: true,
        line: { color: COLORS.selectedA, width: 6 },
        marker: { size: 5, color: COLORS.selectedA },
        hovertemplate:
          `<b>${escapeHtml(label)}</b><br>` +
          "E: %{x:.2f} m<br>N: %{y:.2f} m<br>RL: %{z:.2f} m<extra></extra>",
      },
      {
        type: "scatter3d",
        mode: "markers+text",
        x: [place.center[0]],
        y: [place.center[1]],
        z: [place.center[2]],
        text: [label],
        textposition: "top center",
        textfont: { color: COLORS.selectedA, size: 13 },
        name: "Seçili kontak",
        showlegend: false,
        marker: { size: 8, color: COLORS.selectedA },
        hovertemplate: `<b>${escapeHtml(label)}</b><br>RL: %{z:.2f} m<extra></extra>`,
      },
    ];
  }

  function focusSelectedCandidate() {
    const candidate = selectedCandidate();
    if (!candidate || candidateKind() !== "fault_fault") {
      return;
    }
    const members = selectedMemberIds(candidate)
      .map((id) => featureById(id))
      .filter(Boolean);
    if (!members.length) {
      return;
    }
    const points = members.flatMap((feature) => feature.geometry.points);
    const ranges = [0, 1, 2].map((axis) => {
      const values = points.map((point) => point[axis]);
      const minimum = Math.min(...values);
      const maximum = Math.max(...values);
      const padding = Math.max((maximum - minimum) * 0.2, axis === 2 ? 1 : 2);
      return [minimum - padding, maximum + padding];
    });
    if (!state.view3d) {
      window.Plotly.relayout(scene, {
        "xaxis.range": ranges[0],
        "yaxis.range": ranges[1],
      });
      return;
    }
    window.Plotly.relayout(scene, {
      "scene.xaxis.range": ranges[0],
      "scene.yaxis.range": ranges[1],
      "scene.zaxis.range": ranges[2],
    });
  }

  const PRIORITY_TIER_META = {
    PRIORITY_1_SAME_LEVEL_CONTINUATION: {
      label: "1. Sıra: Aynı Kat Devam",
      badgeClass: "priority-1",
      rank: 1,
      isDistant: false,
    },
    PRIORITY_1_SAME_LEVEL: {
      label: "1. Sıra: Aynı Kat Devam",
      badgeClass: "priority-1",
      rank: 1,
      isDistant: false,
    },
    PRIORITY_2_CROSS_LEVEL_CONTINUATION: {
      label: "2. Sıra: Alt-Üst Kat Devam",
      badgeClass: "priority-2",
      rank: 2,
      isDistant: false,
    },
    PRIORITY_2_CROSS_LEVEL: {
      label: "2. Sıra: Alt-Üst Kat Devam",
      badgeClass: "priority-2",
      rank: 2,
      isDistant: false,
    },
    PRIORITY_3_STEP_LEVEL: {
      label: "3. Sıra: Kademeli Kot",
      badgeClass: "priority-2",
      rank: 3,
      isDistant: false,
    },
    HIGH_PROBABILITY_CONTINUATION: {
      label: "Yüksek Olasılıklı Devam",
      badgeClass: "high",
      rank: 1,
      isDistant: false,
    },
  };
  const DISTANT_PRIORITY_META = {
    label: "Uzak / Jeolog Kararı",
    badgeClass: "distant",
    rank: 3,
    isDistant: true,
  };

  function priorityInfo(tier) {
    if (typeof tier === "string" && PRIORITY_TIER_META[tier]) {
      return PRIORITY_TIER_META[tier];
    }
    return DISTANT_PRIORITY_META;
  }

  function createPriorityBadge(tier) {
    const info = priorityInfo(tier);
    const badge = document.createElement("span");
    badge.className = `priority-badge ${info.badgeClass}`;
    badge.textContent = info.label;
    return badge;
  }

  function reviewLabel(review) {
    if (!review) {
      return "İncelenmedi";
    }
    return {
      accept: "Onaylandı",
      reject: "Reddedildi",
      needs_more_data: "Belirsiz",
    }[review.decision] || "Bilinmiyor";
  }

  function addMetric(container, label, value) {
    const wrapper = document.createElement("div");
    const term = document.createElement("dt");
    const definition = document.createElement("dd");
    term.textContent = label;
    if (value instanceof Node) {
      definition.append(value);
    } else {
      definition.textContent = value === null || value === undefined ? "—" : String(value);
    }
    wrapper.append(term, definition);
    container.append(wrapper);
  }

  function formatNumber(value, digits = 2) {
    if (value === null || value === undefined || value === "") {
      return "—";
    }
    return Number.isFinite(Number(value)) ? Number(value).toFixed(digits) : "—";
  }

  function filteredCandidates() {
    const kind = candidateKind();
    let items = [...candidatesForKind(kind)];
    if (kind === "fault_fault") {
      if (!element("show-all-candidates").checked) {
        items = items.filter(
          (candidate) => !priorityInfo(candidate.priority_tier).isDistant,
        );
      }
      items.sort(
        (first, second) =>
          priorityInfo(first.priority_tier).rank -
          priorityInfo(second.priority_tier).rank,
      );
    }

    const reviewFilter = element("review-filter").value;
    if (reviewFilter === "unreviewed") {
      items = items.filter((candidate) => !candidate.latest_review);
    } else if (reviewFilter !== "all") {
      items = items.filter(
        (candidate) => candidate.latest_review?.decision === reviewFilter,
      );
    }

    const search = element("candidate-search").value.trim().toLocaleLowerCase("tr");
    if (search) {
      items = items.filter((candidate) => {
        const ids = kind === "fault_contact"
          ? [candidate.fault_id, candidate.contact_id]
          : [
            candidate.chain_id,
            ...(candidate.chain_member_ids || [candidate.fault_a, candidate.fault_b]),
          ];
        const searchable = ids
          .filter(Boolean)
          .map((id) => {
            const feature = featureById(id);
            return `${id} ${feature ? featureLabel(feature) : ""}`;
          })
          .join(" ")
          .toLocaleLowerCase("tr");
        return searchable.includes(search);
      });
    }
    if (kind === "fault_fault") {
      items = faultChains(items);
      items.sort(
        (first, second) =>
          priorityInfo(first.priority_tier).rank -
          priorityInfo(second.priority_tier).rank,
      );
    }
    return items;
  }

  function candidateKey(candidate, kind = candidateKind()) {
    return `${kind}:${candidate.candidate_id}`;
  }

  function renderCandidates() {
    if (!state.data) {
      return;
    }
    const kind = candidateKind();
    const allCandidates = candidatesForKind(kind);
    const distantCount = state.data.fault_candidates.filter(
      (candidate) => priorityInfo(candidate.priority_tier).isDistant,
    ).length;
    const filtered = filteredCandidates();
    const shown = filtered.slice(0, state.candidateLimit);
    const body = element("candidate-rows");
    body.replaceChildren();
    element("show-all-candidates").disabled = kind !== "fault_fault";
    element("distant-candidate-count").textContent = String(distantCount);
    element("candidate-total").textContent = String(
      state.data.fault_candidates.length,
    );
    element("candidate-count").textContent = kind === "fault_fault"
      ? `${filtered.length} fay zinciri; ${shown.length} gösteriliyor.`
      : `${filtered.length} aday eşleşti; ${shown.length} gösteriliyor.`;

    for (const candidate of shown) {
      const row = document.createElement("tr");
      row.tabIndex = 0;
      row.setAttribute("role", "button");
      row.dataset.candidateKey = candidateKey(candidate, kind);
      if (row.dataset.candidateKey === state.selectedKey) {
        row.classList.add("selected");
        row.setAttribute("aria-current", "true");
      }
      const pair = document.createElement("td");
      pair.className = "candidate-pair";
      pair.textContent = kind === "fault_contact"
        ? `${candidate.fault_id} · ${candidate.contact_id}`
        : `Zincir ${candidate.chain_id} · ${candidate.member_ids.length} fay`;
      const priorityCell = document.createElement("td");
      if (kind === "fault_fault" || candidate.priority_tier) {
        priorityCell.append(createPriorityBadge(candidate.priority_tier));
      } else {
        const priority = document.createElement("span");
        priority.className = "priority-badge";
        priority.textContent = "—";
        priorityCell.append(priority);
      }
      const statusCell = document.createElement("td");
      const review = document.createElement("span");
      const decision = candidate.latest_review?.decision || "unreviewed";
      review.className = `review-badge ${decision}`;
      review.textContent = reviewLabel(candidate.latest_review);
      statusCell.append(review);
      row.append(pair, priorityCell, statusCell);
      row.addEventListener("click", () => selectCandidate(candidate, kind));
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          selectCandidate(candidate, kind);
        }
      });
      body.append(row);
    }

    const loadMore = element("load-more");
    loadMore.hidden = shown.length >= filtered.length;
    loadMore.textContent = `Daha fazla göster (${Math.max(filtered.length - shown.length, 0)} kaldı)`;
    if (!allCandidates.length) {
      body.innerHTML = '<tr><td colspan="3">Aday yok. Kot ve ölçek profilini seçip Aday Korelasyonları Üret düğmesine basın.</td></tr>';
    } else if (!filtered.length) {
      body.innerHTML = '<tr><td colspan="3">Filtreyle eşleşen aday yok.</td></tr>';
    }
  }

  function fieldOrientation(feature) {
    const attributes = feature.attributes;
    if (Number.isFinite(attributes.datamine_strike)) {
      return `${formatNumber(attributes.datamine_strike)}° / ${formatNumber(attributes.datamine_dip)}° (Datamine)`;
    }
    return `${formatNumber(attributes.strike)}° / ${formatNumber(attributes.dip)}° (PCA)`;
  }

  function renderFeatureDetail(container, feature) {
    const [minimum, maximum] = elevationRange(feature);
    const heading = document.createElement("h3");
    heading.textContent = `${featureLabel(feature)} · ${feature.id}`;
    const metrics = document.createElement("dl");
    metrics.className = "candidate-metrics";
    addMetric(metrics, "Kot aralığı (m)", `${formatNumber(minimum)} – ${formatNumber(maximum)}`);
    addMetric(metrics, "Strike / Dip", fieldOrientation(feature));
    addMetric(
      metrics,
      "PCA–saha açı farkı",
      feature.attributes.angular_error_deg === null ||
        feature.attributes.angular_error_deg === undefined
        ? "—"
        : `${formatNumber(feature.attributes.angular_error_deg)}°`,
    );
    container.append(heading, metrics);
  }

  function renderCandidateDetail(candidate) {
    const detail = element("candidate-detail");
    detail.replaceChildren();
    if (!candidate) {
      detail.className = "empty-state";
      detail.textContent = "Bir aday seçin.";
      document.querySelectorAll("[data-decision]").forEach((button) => {
        button.disabled = true;
      });
      return;
    }

    detail.className = "candidate-detail";
    const kind = candidateKind();
    const heading = document.createElement("h3");
    const selectedFeatures = (candidate.member_ids
      ? candidate.member_ids
      : kind === "fault_contact"
        ? [candidate.fault_id, candidate.contact_id]
        : [candidate.fault_a, candidate.fault_b]
    ).map((id) => featureById(id));
    heading.textContent = candidate.member_ids
      ? `Fay zinciri ${candidate.chain_id} · ${candidate.member_ids.length} parça`
      : selectedFeatures.filter(Boolean).map(featureLabel).join(" ↔ ");
    detail.append(heading);
    for (const feature of selectedFeatures.filter(Boolean)) {
      renderFeatureDetail(detail, feature);
    }

    const evidence = candidate.continuation_evidence || {};
    const orientation = candidate.orientation || {};
    const geometry = candidate.geometry || candidate.geometry_evidence || {};
    const metrics = document.createElement("dl");
    metrics.className = "candidate-metrics";
    addMetric(
      metrics,
      "Strike farkı",
      formatNumber(
        evidence.strike_difference_deg ?? orientation.strike_difference_deg,
      ) + "°",
    );
    addMetric(
      metrics,
      "Dip farkı",
      formatNumber(
        evidence.dip_difference_deg ?? orientation.dip_difference_deg,
      ) + "°",
    );
    addMetric(
      metrics,
      "Düzlem–centroid uzaklığı",
      Number.isFinite(evidence.plane_to_centroid_distance_m)
        ? `${formatNumber(evidence.plane_to_centroid_distance_m)} m`
        : "—",
    );
    addMetric(
      metrics,
      "Kot aşaması",
      {
        same_level: "Aynı kat (±6 m)",
        band_6_20: "Ara kot (6–20 m)",
        band_20_40: "Geniş kot (20–40 m)",
      }[evidence.level_stage] || "—",
    );
    addMetric(
      metrics,
      "Centroid kot farkı",
      Number.isFinite(evidence.centroid_z_difference_m)
        ? `${formatNumber(evidence.centroid_z_difference_m)} m`
        : "—",
    );
    addMetric(
      metrics,
      "Öncelik",
      kind === "fault_fault" || candidate.priority_tier
        ? createPriorityBadge(candidate.priority_tier)
        : "—",
    );
    addMetric(metrics, "İnceleme durumu", reviewLabel(candidate.latest_review));
    addMetric(
      metrics,
      "Centroid mesafesi",
      Number.isFinite(geometry.centroid_distance_m)
        ? `${formatNumber(geometry.centroid_distance_m)} m`
        : "—",
    );
    if (kind === "fault_contact") {
      const relationLabel = {
        intersection: "Kesişme (Intersection)",
        termination: "Sonlanma (Termination)",
        proximity: "Yakınlık (Proximity)",
        distant: "Uzak",
      }[candidate.geometric_relation] || "Belirsiz";
      addMetric(metrics, "Geometrik ilişki adayı", relationLabel);
      addMetric(
        metrics,
        "En kısa 3B parça mesafesi",
        Number.isFinite(geometry.min_segment_distance_3d_m)
          ? `${formatNumber(geometry.min_segment_distance_3d_m)} m`
          : "—",
      );
      addMetric(
        metrics,
        "Olası yer değiştirme",
        candidate.possible_offset_candidate
          ? `Evet (${(candidate.offset_evidence?.paired_contact_ids || []).join(", ")})`
          : "Hayır",
      );
    }
    detail.append(metrics);
    if (candidate.latest_review?.note) {
      const note = document.createElement("p");
      note.className = "previous-note";
      note.textContent = `Son not: ${candidate.latest_review.note}`;
      detail.append(note);
    }
    document.querySelectorAll("[data-decision]").forEach((button) => {
      button.disabled = state.savingReview;
    });
  }

  function selectCandidate(candidate, kind = candidateKind()) {
    state.focusFeatureId = null;
    state.selectedKey = candidateKey(candidate, kind);
    renderCandidates();
    renderCandidateDetail(candidate);
    renderScene();
  }

  function updateFeatureCounts() {
    const counts = { main: 0, single: 0, contact: 0 };
    for (const feature of features()) {
      counts[featureCategory(feature)] += 1;
    }
    element("main-fault-count").textContent = String(counts.main);
    element("single-trace-count").textContent = String(counts.single);
    element("contact-count").textContent = String(counts.contact);
  }

  function populateContactSelect() {
    const select = element("contact-select");
    const previous = state.focusFeatureId || select.value;
    select.replaceChildren();
    const contacts = features().filter((feature) => feature.type === "Contact");
    for (const contact of contacts) {
      const option = document.createElement("option");
      option.value = contact.id;
      const [minimum, maximum] = elevationRange(contact);
      const kot = minimum === maximum
        ? `${formatNumber(minimum)} m`
        : `${formatNumber(minimum)}–${formatNumber(maximum)} m`;
      option.textContent = `${contact.id} · ${contact.layer} · ${kot}`;
      select.append(option);
    }
    if ([...select.options].some((option) => option.value === previous)) {
      select.value = previous;
    }
    loadContactContext();
  }

  function loadContactContext() {
    const contact = featureById(element("contact-select").value);
    const location = element("contact-location");
    if (location) {
      location.textContent = contact
        ? featurePlaceText(contact)
        : "Listeden bir kontak seçin. Harita o izin bulunduğu yere gider.";
    }
    const context = contact?.geological_context || {};
    element("unit-a").value = context.unit_a || "";
    element("unit-b").value = context.unit_b || "";
    element("contact-type").value = context.contact_type || "";
    element("stratigraphic-order").value = context.stratigraphic_order || "";
    element("ore-body").value = context.ore_body || "";
    element("ore-wall").value = context.ore_wall || "";
    element("geologist-note").value = context.geologist_note || "";
  }

  function reviewPayload(candidateIds, decision) {
    return {
      candidate_type: candidateKind(),
      candidate_id: candidateIds[0],
      candidate_ids: candidateIds,
      decision,
      reviewer: element("reviewer").value.trim() || "local",
      note: element("review-note").value,
    };
  }

  function applyLocalReview(candidateIds, decision) {
    const review = {
      decision,
      reviewer: element("reviewer").value.trim() || "local",
      note: element("review-note").value,
      created_at: new Date().toISOString(),
    };
    const wanted = new Set(candidateIds);
    for (const candidate of candidatesForKind()) {
      const pairId = candidate.candidate_id || `${candidate.fault_a}::${candidate.fault_b}`;
      if (wanted.has(pairId)) {
        candidate.latest_review = review;
      }
    }
  }

  async function saveReview(decision) {
    const candidate = selectedCandidate();
    if (!candidate || state.savingReview) {
      return;
    }
    const candidateIds = candidate.pair_ids || [candidate.candidate_id];
    const buttons = [...document.querySelectorAll("[data-decision]")];
    state.savingReview = true;
    buttons.forEach((button) => {
      button.disabled = true;
    });
    setStatus("İnceleme SQLite veritabanına kaydediliyor...");
    try {
      await requestJson("/api/reviews", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(reviewPayload(candidateIds, decision)),
      });
      applyLocalReview(candidateIds, decision);
      renderCandidates();
      renderCandidateDetail(selectedCandidate());
      setStatus(
        candidate.member_ids
          ? `Fay zinciri kaydedildi (${candidateIds.length} bağlantı).`
          : "Karar kaydedildi; durum rozeti güncellendi.",
      );
      await loadReport();
    } catch (error) {
      setStatus(`Karar kaydedilemedi: ${error.message}`, true);
    } finally {
      state.savingReview = false;
      buttons.forEach((button) => {
        button.disabled = !selectedCandidate();
      });
    }
  }

  async function approveFilteredPriorityOne() {
    const ids = filteredCandidates()
      .filter((candidate) =>
        candidate.priority_tier === "PRIORITY_1_SAME_LEVEL_CONTINUATION"
        || candidate.priority_tier === "PRIORITY_1_SAME_LEVEL",
      )
      .flatMap((candidate) => candidate.pair_ids || [candidate.candidate_id]);
    const uniqueIds = [...new Set(ids)];
    if (!uniqueIds.length) {
      setStatus("Filtrelenen listede onaylanacak 1. sıra zinciri yok.", true);
      return;
    }
    const button = element("approve-priority-one");
    button.disabled = true;
    try {
      await requestJson("/api/reviews", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(reviewPayload(uniqueIds, "accept")),
      });
      applyLocalReview(uniqueIds, "accept");
      renderCandidates();
      renderCandidateDetail(selectedCandidate());
      setStatus(`${uniqueIds.length} adet 1. sıra bağlantısı onaylandı.`);
    } catch (error) {
      setStatus(`Toplu onay kaydedilemedi: ${error.message}`, true);
    } finally {
      button.disabled = false;
    }
  }

  async function saveContactContext() {
    if (state.savingContact) {
      return;
    }
    const context = {
      unit_a: element("unit-a").value.trim() || null,
      unit_b: element("unit-b").value.trim() || null,
      contact_type: element("contact-type").value.trim() || null,
      stratigraphic_order: element("stratigraphic-order").value.trim() || null,
      ore_body: element("ore-body").value.trim() || null,
      ore_wall: element("ore-wall").value || null,
      geologist_note: element("geologist-note").value.trim() || null,
    };
    state.savingContact = true;
    element("save-contact-context").disabled = true;
    try {
      const result = await requestJson("/api/contact-context", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          contact_id: element("contact-select").value,
          context,
        }),
      });
      const contact = featureById(element("contact-select").value);
      if (contact) {
        contact.geological_context = result.context;
      }
      loadContactContext();
      const reading = result.context.boundary_role === "ore_boundary"
        ? `${result.context.ore_body}, ${result.context.ore_wall === "hw" ? "tavan" : "taban"}`
        : "cevher sınırı okunmadı";
      setStatus(`Kontak bağlamı kaydedildi. ${reading}.`);
    } catch (error) {
      setStatus(`Kontak bağlamı kaydedilemedi: ${error.message}`, true);
    } finally {
      state.savingContact = false;
      element("save-contact-context").disabled = false;
    }
  }

  function addSummaryCard(container, label, value) {
    const card = document.createElement("dl");
    card.className = "summary-card";
    addMetric(card, label, value);
    container.append(card);
  }

  function renderReport() {
    if (!state.report) {
      return;
    }
    const report = state.report;
    element("report-method").textContent =
      `Sürüm ${report.report_version} · ${report.method}`;
    const summary = report.summary;
    const cards = element("report-summary");
    cards.replaceChildren();
    [
      ["Ana faylar", summary.main_fault_count],
      ["Tekil izler", summary.single_trace_count],
      ["Kontaklar", summary.contact_count],
      ["Fay–fay adayları", summary.fault_candidate_count],
      ["Yüksek öncelik", summary.high_priority_continuation_count],
      ["Onaylanan", summary.approved_candidate_count],
      ["Reddedilen", summary.rejected_candidate_count],
      ["Belirsiz", summary.uncertain_candidate_count],
      ["İncelenen aday", summary.reviewed_candidate_count],
      ["PCA–saha karşılaştırması", summary.field_orientation_comparison_count],
      ["3B fay–kontak kesişimi", summary.implicit_fault_contact_intersection_count],
    ].forEach(([label, value]) => addSummaryCard(cards, label, value ?? 0));

    const validation = element("validation-summary");
    validation.replaceChildren();
    const limitation = report.claims.find(
      (claim) => claim.claim_type === "correlation_validation_limitation",
    );
    const validationCard = document.createElement("div");
    validationCard.className = "validation-card";
    validationCard.textContent = limitation
      ? `Korelasyon performansı ölçülmedi: etiketli doğrulama çifti ${limitation.metrics.labelled_validation_pair_count}; precision/recall mevcut değil.`
      : "Korelasyon doğrulama bilgisi bulunamadı.";
    validation.append(validationCard);
    const fieldLimitation = report.claims.find(
      (claim) => claim.claim_type === "field_validation_limitation",
    );
    const fieldCard = document.createElement("div");
    fieldCard.className = "validation-card";
    fieldCard.textContent = fieldLimitation
      ? `Saha karşılaştırması olmayan ana fay: ${fieldLimitation.metrics.uncompared_main_fault_count}.`
      : "Tüm ana fayların PCA–saha karşılaştırması mevcut.";
    validation.append(fieldCard);
    const reviewCard = document.createElement("div");
    reviewCard.className = "validation-card";
    reviewCard.textContent =
      "Yüksek öncelik inceleme sırasıdır; tek başına doğrulanmış jeolojik devam veya ilişki kanıtı değildir.";
    validation.append(reviewCard);
    renderReportClaims();
  }

  function visibleReportClaims() {
    const filter = element("report-claim-filter").value;
    let claims = state.report?.claims || [];
    if (filter === "high_priority") {
      claims = claims.filter(
        (claim) =>
          claim.claim_type === "fault_correlation_candidate" &&
          !priorityInfo(claim.metrics?.priority_tier).isDistant,
      );
    } else if (filter !== "all") {
      claims = claims.filter((claim) => claim.claim_type === filter);
    }
    return claims;
  }

  function renderReportClaims() {
    const container = element("report-claims");
    const claims = visibleReportClaims();
    const shown = claims.slice(0, state.reportLimit);
    container.replaceChildren();
    for (const claim of shown) {
      const card = document.createElement("article");
      card.className = "report-claim";
      const heading = document.createElement("div");
      heading.className = "report-claim-heading";
      const type = document.createElement("span");
      type.textContent = claim.claim_type.replaceAll("_", " ");
      const status = document.createElement("span");
      status.className = `claim-status ${claim.status || ""}`;
      status.textContent = claim.status || "kanıt";
      heading.append(type, status);
      const statement = document.createElement("p");
      statement.textContent = claim.statement;
      const links = document.createElement("small");
      links.textContent = (claim.feature_ids || []).join(" · ");
      card.append(heading, statement, links);
      if (claim.uncertainty) {
        const uncertainty = document.createElement("small");
        uncertainty.textContent = ` · ${claim.uncertainty}`;
        card.append(uncertainty);
      }
      container.append(card);
    }
    const loadMore = element("load-report-claims");
    loadMore.hidden = shown.length >= claims.length;
    loadMore.textContent =
      `Daha fazla kanıt göster (${Math.max(claims.length - shown.length, 0)} kaldı)`;
    if (!claims.length) {
      container.textContent = "Bu filtrede rapor kanıtı yok.";
    }
  }

  async function loadReport() {
    try {
      state.report = await requestJson("/api/report");
      renderReport();
    } catch (error) {
      if (noteConnectionFailure(error, loadReport)) {
        element("report-method").textContent = "Sunucu bağlantısı kurulamadı";
        return;
      }
      element("report-method").textContent = `Rapor yüklenemedi: ${error.message}`;
      setStatus(`Chief Geologist raporu alınamadı: ${error.message}`, true);
    }
  }

  function readScaleLimits() {
    const same = readMeters("limit-same");
    const nearest = readMeters("limit-nearest");
    const strike = readMeters("limit-strike");
    const dip = readMeters("limit-dip");
    const band = readMeters("limit-band");
    const far = readMeters("limit-far");
    if ([same, nearest, strike, dip, band, far].some((value) => value === null)) {
      setStatus("Sınır kutuları boş bırakılamaz.", true);
      return null;
    }
    if (nearest < 0 || same < 0 || band < 0 || far < 0 || strike < 0 || strike > 180 || dip < 0 || dip > 90) {
      setStatus("Sınır aralığı geçersiz.", true);
      return null;
    }
    if (!(same < band && band < far)) {
      setStatus("Aynı kot, ara kot ve uzak kot küçükten büyüğe olmalı.", true);
      return null;
    }
    return {
      same_m: same,
      nearest_m: nearest,
      strike_deg: strike,
      dip_deg: dip,
      band_m: band,
      far_m: far,
    };
  }

  function applyScaleDefaults(profile) {
    const values = SCALE_DEFAULTS[profile];
    if (!values) {
      return;
    }
    Object.entries(values).forEach(([id, value]) => {
      const input = element(id);
      if (input) {
        input.value = String(value);
      }
    });
  }

  function filterPayload() {
    const payload = {};
    if (state.customLimits) {
      const limits = readScaleLimits();
      if (limits) {
        payload.limits = limits;
      }
    } else {
      const profile = element("scale-profile");
      payload.scale_profile = profile ? profile.value : "standart_saha";
    }
    const center = readMeters("level-center");
    if (center !== null) {
      payload.z = center;
      payload.tolerance_m = Math.max(0, readMeters("level-tolerance") ?? 6);
    }
    return payload;
  }

  function endpointLink(first, second) {
    const leftPoints = first.geometry.points;
    const rightPoints = second.geometry.points;
    if (leftPoints.length < 2 || rightPoints.length < 2) {
      return null;
    }
    const leftEnds = [leftPoints[0], leftPoints[leftPoints.length - 1]];
    const rightEnds = [rightPoints[0], rightPoints[rightPoints.length - 1]];
    let best = null;
    let bestDistance = Infinity;
    for (const left of leftEnds) {
      for (const right of rightEnds) {
        const distance = Math.hypot(
          left[0] - right[0],
          left[1] - right[1],
          left[2] - right[2],
        );
        if (distance < bestDistance) {
          bestDistance = distance;
          best = [left, right];
        }
      }
    }
    return best;
  }

  function pushLink(bucket, segment) {
    if (bucket.x.length) {
      bucket.x.push(null);
      bucket.y.push(null);
      bucket.z.push(null);
    }
    bucket.x.push(segment[0][0], segment[1][0]);
    bucket.y.push(segment[0][1], segment[1][1]);
    bucket.z.push(segment[0][2], segment[1][2]);
  }

  function limitTraces() {
    const joined = { x: [], y: [], z: [] };
    const stepped = { x: [], y: [], z: [] };
    const pairs = [
      ...(state.data?.fault_candidates || []),
      ...(state.contactContinuations || []),
    ];
    for (const candidate of pairs) {
      const first = featureById(candidate.fault_a);
      const second = featureById(candidate.fault_b);
      if (!first || !second || !featureVisible(first) || !featureVisible(second)) {
        continue;
      }
      const segment = endpointLink(first, second);
      if (!segment) {
        continue;
      }
      const merged = candidate.relation_status === "AUTO_MERGED" || candidate.automatic_relation === true;
      pushLink(merged ? joined : stepped, segment);
    }
    const traces = [];
    const mode = state.view3d ? "scatter3d" : "scattergl";
    if (joined.x.length) {
      const trace = {
        type: mode,
        mode: "lines",
        x: joined.x,
        y: joined.y,
        name: "Birleşen devam",
        line: { color: COLORS.selectedA, width: state.view3d ? 6 : 3 },
        hoverinfo: "name",
      };
      if (state.view3d) {
        trace.z = joined.z;
      }
      traces.push(trace);
    }
    if (stepped.x.length) {
      const trace = {
        type: mode,
        mode: "lines",
        x: stepped.x,
        y: stepped.y,
        name: "Kot basamağı",
        line: { color: "#9eb1b1", width: state.view3d ? 4 : 2, dash: "dot" },
        hoverinfo: "name",
      };
      if (state.view3d) {
        trace.z = stepped.z;
      }
      traces.push(trace);
    }
    return traces;
  }

  function projectStatusText() {
    return (
      `${state.data.features.filter((feature) => feature.layer === "FAY_HAT").length} ana fay · ` +
      `${state.data.features.filter((feature) => feature.attributes && feature.attributes.is_single_trace).length} tekil iz · ` +
      `${state.data.features.filter((feature) => feature.type === "Contact").length} kontak. ` +
      "Filtreli DXF: filtreli-kot_st.dxf (string) + filtreli-kot_wftr.dxf (wireframe)."
    );
  }

  async function applyProjectData(data) {
    state.data = data;
    updateFeatureCounts();
    const sourceNames = [...new Set(features().map((feature) => feature.source_file).filter(Boolean))];
    element("scene-source").textContent = sourceNames.length
      ? `Açık dosya: ${sourceNames.join(" · ")}`
      : "Açık dosya yok. Fay veya kontak DXF seçin.";
    await renderScene();
    await loadReport();
  }

  function scheduleLimitApply() {
    window.clearTimeout(state.levelTimer);
    state.levelTimer = window.setTimeout(() => {
      applyLimits();
    }, 400);
  }

  async function applyLimits() {
    if (!state.data) {
      return;
    }
    if (state.customLimits && !readScaleLimits()) {
      return;
    }
    if (state.limitRunning) {
      state.limitPending = true;
      return;
    }
    state.limitRunning = true;
    const button = element("correlate");
    button.disabled = true;
    setStatus("Sınırlar uygulanıyor…");
    try {
      const result = await requestJson("/api/correlate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(filterPayload()),
      });
      state.contactContinuations = result.contact_continuations || [];
      await applyProjectData(await requestJson("/api/data"));
      const joinedFaults =
        result.fault_auto_merged_count ??
        (state.data.fault_candidates || []).filter(
          (candidate) => candidate.relation_status === "AUTO_MERGED",
        ).length;
      const joinedContacts =
        result.contact_auto_merged_count ??
        state.contactContinuations.filter(
          (candidate) => candidate.relation_status === "AUTO_MERGED",
        ).length;
      const faultOriented = result.faults_with_orientation ?? "?";
      const contactOriented = result.contacts_with_orientation ?? "?";
      const faultCandidates = result.fault_candidate_count ?? 0;
      const contactCandidates = (result.contact_continuations || []).length;
      setStatus(
        `Sınırlar uygulandı. ${result.fault_count ?? 0} fay (${faultOriented} yönelimli), ` +
          `${result.contact_count ?? 0} kontak (${contactOriented} yönelimli); ` +
          `${faultCandidates} fay adayı / ${joinedFaults} birleşir, ` +
          `${contactCandidates} kontak adayı / ${joinedContacts} birleşir.`,
      );
    } catch (error) {
      if (!noteConnectionFailure(error, applyLimits)) {
        setStatus(`Sınırlar uygulanamadı: ${error.message}`, true);
      }
    } finally {
      state.limitRunning = false;
      button.disabled = false;
      if (state.limitPending) {
        state.limitPending = false;
        applyLimits();
      }
    }
  }

  async function correlateCandidates() {
    await applyLimits();
  }

  async function chooseExportFile() {
    if (typeof window.showSaveFilePicker === "function") {
      try {
        const handle = await window.showSaveFilePicker({
          types: [
            {
              description: "DXF arşivi",
              accept: { "application/zip": [".zip"] },
            },
          ],
        });
        return { handle, name: handle.name };
      } catch (error) {
        if (error && error.name === "AbortError") {
          return null;
        }
      }
    }
    const typed = window.prompt("Dosya adını yazın");
    if (typed === null) {
      return null;
    }
    const name = typed.trim();
    if (!name) {
      setStatus("Dosya adını yazın.", true);
      return null;
    }
    return {
      handle: null,
      name: name.toLowerCase().endsWith(".zip") ? name : `${name}.zip`,
    };
  }

  async function exportFilteredDxf() {
    if (!levelCorridor()) {
      setStatus("Filtreli DXF için hedef kot girin.", true);
      return;
    }
    const target = await chooseExportFile();
    if (!target) {
      return;
    }
    const button = element("export-filtered-dxf");
    button.disabled = true;
    setStatus("Filtreli DXF hazırlanıyor…");
    try {
      let response;
      try {
        response = await fetch("/api/export/filtered-dxf", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(filterPayload()),
        });
      } catch (error) {
        throw connectionFailure();
      }
      if (!response.ok) {
        let message = "DXF indirilemedi.";
        try {
          const payload = await response.json();
          message = payload.error || message;
        } catch (readError) {
          message = await response.text();
        }
        throw new Error(message);
      }
      const blob = await response.blob();
      if (target.handle) {
        const writable = await target.handle.createWritable();
        await writable.write(blob);
        await writable.close();
      } else {
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = target.name;
        document.body.append(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
      }
      const joined = Number(response.headers.get("X-Joined-Count") || "0");
      const surfaces = Number(response.headers.get("X-Surface-Count") || "0");
      const strikeDip = Number(response.headers.get("X-StrikeDip-Count") || "0");
      const surfaceEdges = Number(response.headers.get("X-Surface-Edge-Count") || "0");
      const parts = [
        `${target.name} kaydedildi. İçinde birleşik izler ve wireframe kenarları (filtreli-kot_st.dxf) ile kapalı üçgenler (filtreli-kot_wftr.dxf) var.`,
      ];
      if (joined > 0) {
        parts.push(`${joined} devam izi string katmanında birleştirildi.`);
      }
      parts.push(`${strikeDip} strike/dip işareti.`);
      if (surfaces > 0) {
        parts.push(
          `${surfaces} yüzey üçgeni wireframe'de; ${surfaceEdges} kenar string dosyasında.`,
        );
      } else {
        parts.push("Yüzey yok: önce örtük model kurun.");
      }
      setStatus(parts.join(" "));
    } catch (error) {
      if (!noteConnectionFailure(error, exportFilteredDxf)) {
        setStatus(`Filtreli DXF indirilemedi: ${error.message}`, true);
      }
    } finally {
      button.disabled = false;
    }
  }

  async function downloadLevelCard() {
    const button = element("download-level-card");
    button.disabled = true;
    try {
      const card = await requestJson("/api/level-card");
      const blob = new Blob([JSON.stringify(card, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${card.level.name || "kat"}-kat-karti.json`;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      const readings = card.traces.filter((trace) => trace.ore_reading).length;
      setStatus(`Kat kartı indirildi. ${readings} cevher sınırı okuması var.`);
    } catch (error) {
      setStatus(`Kat kartı indirilemedi: ${error.message}`, true);
    } finally {
      button.disabled = false;
    }
  }

  async function importDxf() {
    const faultInput = element("import-fault-dxf");
    const contactInput = element("import-contact-dxf");
    const faultFile = faultInput.files[0];
    const contactFile = contactInput.files[0];
    if (!faultFile && !contactFile) {
      setStatus("İçe aktarmak için bir fay veya kontak DXF dosyası seçin.", true);
      return;
    }
    const body = new FormData();
    if (faultFile) {
      body.append("fault", faultFile, faultFile.name);
    }
    if (contactFile) {
      body.append("contact", contactFile, contactFile.name);
    }
    const button = element("import-dxf");
    button.disabled = true;
      setStatus("Seçilen DXF okunuyor. Büyük dosyada bu biraz sürebilir.");
    try {
      const result = await requestJson("/api/import/dxf", { method: "POST", body });
      faultInput.value = "";
      contactInput.value = "";
      state.modelMeshes = null;
      state.showModelMeshes = false;
      state.selectedKey = null;
      state.focusFeatureId = null;
      state.inspectId = null;
      state.isolateId = null;
      hideInspector();
      updateIsolateButton();
      state.contactContinuations = [];
      state.view3d = false;
      const toggle = element("view-3d");
      if (toggle) {
        toggle.checked = false;
      }
      const label = element("view-3d-label");
      if (label) {
        label.textContent = "Kapalı";
      }
      if (result.scene) {
        await applyProjectData(result.scene);
      } else {
        await loadData();
      }
      const opened = [result.fault_file, result.contact_file].filter(Boolean);
      setStatus(
        `DXF açıldı: ${opened.join(" · ")} ` +
        `(${result.fault_count} fay, ${result.contact_count} kontak). ` +
        "Sınırlar uygulanıyor.",
      );
      scheduleLimitApply();
    } catch (error) {
      if (!noteConnectionFailure(error, importDxf)) {
        setStatus(`DXF içe aktarılamadı: ${error.message}`, true);
      }
    } finally {
      button.disabled = false;
    }
  }

  async function loadData() {
    try {
      await applyProjectData(await requestJson("/api/data"));
      setStatus(projectStatusText());
    } catch (error) {
      if (!noteConnectionFailure(error, loadData)) {
        setStatus(`Veri yüklenemedi: ${error.message}`, true);
      }
    }
  }

  function setActiveTab(tabId) {
    document.querySelectorAll(".tab-button").forEach((button) => {
      const active = button.dataset.tab === tabId;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", String(active));
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      const active = panel.id === tabId;
      panel.hidden = !active;
      panel.classList.toggle("active", active);
    });
    if (tabId === "review-view" && window.Plotly) {
      window.Plotly.Plots.resize(scene);
    }
    if (tabId === "raster-view") {
      const frame = element("raster-frame");
      if (!frame.getAttribute("src")) {
        frame.src = frame.dataset.src;
      }
    }
  }

  function hideInspector() {
    const card = element("inspector");
    if (card) {
      card.hidden = true;
    }
  }

  function orientationSentence(feature) {
    const attributes = feature.attributes || {};
    const points = feature.geometry?.points || [];
    const dip = Number(attributes.dip);
    const flatTrace = points.length < 3
      || attributes.orientation_status === "plan_strike_only"
      || !Number.isFinite(dip);
    if (flatTrace) {
      return "Hesaplanmadı - Sadece Doğrultu";
    }
    const strike = Number(attributes.strike);
    const strikeText = Number.isFinite(strike) ? formatNumber(strike) : "—";
    return `${strikeText}° / ${formatNumber(dip)}°`;
  }

  function structureIdentity(feature) {
    const grouped = Number(feature.attributes?.grouped_trace_count) > 1;
    if (grouped) {
      return `Birleşmiş Grup #${feature.id}`;
    }
    if (feature.type === "Contact") {
      return `Kontak #${feature.id}`;
    }
    return `Fay #${feature.id}`;
  }

  function structureStanding(feature) {
    const attributes = feature.attributes || {};
    const quality = attributes.orientation_quality || {};
    if (attributes.orientation_status === "computed_unvalidated" && quality.surface_eligible !== false) {
      return "Geçerli 3B Düzlem";
    }
    if (Number.isFinite(Number(attributes.dip)) && attributes.orientation_status !== "plan_strike_only") {
      return "Geçerli 3B Düzlem";
    }
    return "Hesaplama Dışı";
  }

  function openInspector(featureId) {
    const feature = featureById(featureId);
    const card = element("inspector");
    if (!feature || !card) {
      return;
    }
    state.inspectId = feature.id;
    if (state.isolateId) {
      state.isolateId = feature.id;
      updateIsolateButton();
    }
    const points = feature.geometry?.points || [];
    const [minimum, maximum] = elevationRange(feature);
    element("inspector-identity").textContent = structureIdentity(feature);
    element("inspector-orientation").textContent = orientationSentence(feature);
    element("inspector-geometry").textContent =
      `${points.length} nokta · Z kot farkı ${formatNumber(maximum - minimum)} m`;
    element("inspector-status").textContent = structureStanding(feature);
    card.hidden = false;
  }

  function updateIsolateButton() {
    const button = element("isolate-structure");
    if (!button) {
      return;
    }
    const active = Boolean(state.isolateId);
    button.setAttribute("aria-pressed", String(active));
    button.textContent = active ? "Tümünü Göster" : "Sadece Seçili Yapıyı Göster";
  }

  function toggleIsolate() {
    if (!state.inspectId || !featureById(state.inspectId)) {
      setStatus("Önce sahnede bir iz veya yüzey seçin.");
      return;
    }
    state.isolateId = state.isolateId === state.inspectId ? null : state.inspectId;
    updateIsolateButton();
    renderScene();
  }

  function bindSceneClick() {
    if (state.sceneClickBound || !scene || typeof scene.on !== "function") {
      return;
    }
    scene.on("plotly_click", (event) => {
      const point = event.points && event.points[0];
      const featureId = point && point.data && point.data.meta && point.data.meta.featureId;
      if (!featureId) {
        return;
      }
      openInspector(featureId);
    });
    state.sceneClickBound = true;
  }

  function syncOpacityLabel(inputId, labelId) {
    const input = element(inputId);
    const label = element(labelId);
    if (!input || !label) {
      return;
    }
    label.textContent = `${input.value}%`;
    input.setAttribute("aria-valuenow", input.value);
  }

  function wireControls() {
    document.querySelectorAll(".tab-button").forEach((button) => {
      button.addEventListener("click", () => setActiveTab(button.dataset.tab));
    });
    [
      "show-main-faults",
      "show-single-traces",
      "show-contacts",
    ].forEach((id) => element(id).addEventListener("change", renderScene));
    [
      ["fault-opacity", "fault-opacity-label"],
      ["contact-opacity", "contact-opacity-label"],
    ].forEach(([inputId, labelId]) => {
      element(inputId).addEventListener("input", () => {
        syncOpacityLabel(inputId, labelId);
        renderScene();
      });
    });
    element("isolate-structure").addEventListener("click", toggleIsolate);
    element("inspector-close").addEventListener("click", () => {
      state.inspectId = null;
      if (state.isolateId) {
        state.isolateId = null;
        updateIsolateButton();
        renderScene();
      }
      hideInspector();
    });
    element("retry-connection").addEventListener("click", () => {
      const retry = state.retryAction || loadData;
      const alert = element("connection-alert");
      if (alert) {
        alert.hidden = true;
      }
      retry();
    });
    element("scale-profile").addEventListener("change", () => {
      state.customLimits = false;
      applyScaleDefaults(element("scale-profile").value);
      scheduleLimitApply();
    });
    const scheduleLevelRender = () => {
      refreshLevelWindow();
      renderScene();
      scheduleLimitApply();
    };
    ["level-center", "level-tolerance"].forEach((id) => {
      element(id).addEventListener("input", scheduleLevelRender);
    });
    ["limit-same", "limit-nearest", "limit-strike", "limit-dip", "limit-band", "limit-far"].forEach((id) => {
      element(id).addEventListener("input", () => {
        state.customLimits = true;
        scheduleLevelRender();
      });
    });
    element("level-clear").addEventListener("click", () => {
      element("level-center").value = "";
      scheduleLevelRender();
    });
    element("view-3d").addEventListener("change", () => {
      if (element("view-3d").checked && !levelCorridor()) {
        element("view-3d").checked = false;
        setStatus("3B görünüm için hedef kot girin.", true);
        return;
      }
      state.view3d = element("view-3d").checked;
      element("view-3d-label").textContent = state.view3d ? "Açık" : "Kapalı";
      renderScene();
    });
    element("correlate").addEventListener("click", correlateCandidates);
    element("export-filtered-dxf").addEventListener("click", exportFilteredDxf);
    refreshLevelWindow();
    element("report-claim-filter").addEventListener("change", () => {
      state.reportLimit = REPORT_PAGE_SIZE;
      renderReportClaims();
    });
    element("load-report-claims").addEventListener("click", () => {
      state.reportLimit += REPORT_PAGE_SIZE;
      renderReportClaims();
    });
    element("refresh-report").addEventListener("click", loadReport);
    element("import-dxf").addEventListener("click", importDxf);
    element("reset-camera").addEventListener("click", async () => {
      await renderScene();
      if (!state.view3d) {
        window.Plotly?.relayout(scene, {
          "xaxis.autorange": true,
          "yaxis.autorange": true,
        });
        return;
      }
      const corridor = levelCorridor();
      const camera = {
        "scene.xaxis.autorange": true,
        "scene.yaxis.autorange": true,
      };
      if (corridor) {
        const span = corridor.zmax - corridor.zmin;
        const pad = span === 0 ? 0.5 : Math.max(span * 0.08, 0.25);
        camera["scene.zaxis.autorange"] = false;
        camera["scene.zaxis.range"] = [corridor.zmin - pad, corridor.zmax + pad];
      } else {
        camera["scene.zaxis.autorange"] = true;
      }
      window.Plotly?.relayout(scene, camera);
    });
    const cameraButton = element("reset-camera");
    if (cameraButton && !element("build-model")) {
      const buildButton = document.createElement("button");
      buildButton.id = "build-model";
      buildButton.type = "button";
      buildButton.className = "secondary-button";
      buildButton.textContent = "3B Yüzeyleri Üret / Göster";
      cameraButton.insertAdjacentElement("beforebegin", buildButton);
      buildButton.addEventListener("click", buildModelSurfaces);
    }
    window.addEventListener("resize", () => {
      if (window.Plotly) {
        window.Plotly.Plots.resize(scene);
      }
    });
  }

  wireControls();
  if (!window.Plotly) {
    setStatus("Yerel Plotly kütüphanesi yüklenemedi; çevrimdışı 3B görünüm açılamıyor.", true);
  }
  loadData();
})();