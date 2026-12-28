<script setup>
import { publicAsset } from "./publicAsset.js";
import { ref, computed, shallowRef } from "vue";
import Spar from "./Spar.vue";
import { plan } from "./spar";
const props = defineProps(["who", "session"]);
const emit = defineEmits(["note"]);
const s = computed(() => props.session);
const data = shallowRef(),
  error = ref("");
const files = ["lab/spar", "native/shapes"];
Promise.all(files.map(async (k) => (await fetch(publicAsset(k + ".json"))).json()))
  .then(([spar, shapes]) => {
    data.value = {
      spar,
      shapes: Object.fromEntries(
        Object.entries(shapes).map(([k, bb]) => [
          k,
          bb.map((b) => b.slice(0, 4).map((x) => x / 65536)),
        ]),
      ),
    };
  })
  .catch(() => (error.value = "离线样本加载失败，请重新打开页面"));
function reset() {
  s.value.config = plan(props.who, props.who === "Luke" ? "Ryu" : "Luke");
}
if (!s.value.config) reset();
function record(detail) {
  const config = s.value.config;
  const who = config.players[0].who;
  emit("note", {
    c: who,
    tag: "立回",
    title: detail.split(" · ")[0],
    body: detail + "\n",
    link: { who, config: JSON.parse(JSON.stringify(config)) },
  });
}
</script>
<template>
  <section class="desk">
    <p v-if="error">{{ error }}</p>
    <Spar
      v-else-if="data"
      :config="s.config"
      :data="data.spar"
      :shapes="data.shapes"
      @reset="reset"
      @record="record"
    />
    <p v-else>读取沙盘…</p>
  </section>
</template>
<style>
.desk {
  font-size: 14px;
}
.desk p,
.desk small {
  color: var(--sub);
  line-height: 1.7;
  font-size: 13px;
}
.desk .plate,
.desk .hero {
  background: #211b2b;
  border: 1px solid #393045;
  padding: 11px 13px;
  margin: 9px 0;
  border-radius: 15px;
}
.desk .hero {
  background: linear-gradient(145deg, #322642, #251f32);
  padding: 20px;
}
.desk .hero h2 {
  font-size: 21px;
  margin: 13px 0 6px;
}
.desk .hero span,
.desk .link,
.desk summary {
  color: var(--gold);
}
.desk .hero p {
  color: #e0d7eb;
}
.desk .primary {
  width: auto;
  margin: 0;
  min-height: 42px;
  font-size: 14px;
  background: var(--gold);
  color: #291c17;
  font-weight: 700;
  border-radius: 10px;
  padding: 0 14px;
}
.desk .between,
.desk .duo,
.desk .filters {
  display: flex;
  align-items: center;
  gap: 6px;
  justify-content: space-between;
  width: 100%;
  min-width: 0;
}
.desk .duo > *,
.desk .filters > * {
  min-width: 0;
  flex: 1;
}
.desk .filters > :first-child {
  flex: 1.22;
}
.desk .mint {
  color: #63e2da;
}
.desk .purple {
  color: #c6a4fc;
}
.desk .meter {
  height: 4px;
  background: #42394c;
  border-radius: 5px;
  overflow: hidden;
  margin: 2px 5px;
}
.desk .meter i {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, #bc99ed, #ffbd86);
}
.desk .plot {
  width: 100%;
  display: block;
  background: #15121e;
  border-radius: 10px;
  margin: 7px 0;
}
.desk input[type="range"] {flex:1;}
.desk input[type="number"] {
  width: 60px;
  color: inherit;
  border: 1px solid var(--border);
  background: #17121f;
  border-radius: 6px;
  padding: 7px;
}
.desk summary {
  padding: 9px 0;
  font-size: 13px;
}
.desk .full {
  width: 100%;
}
.desk .trigger {
  font-size: 13px;
  padding: 0 5px;
  gap: 2px;
}
</style>
