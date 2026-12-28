<script setup>
import {
  House,
  Clapperboard,
  SlidersHorizontal,
  ChevronDown,
  ArrowRight,
  ArrowLeft,
  ArrowDown,
  ArrowUpRight,
  X,
  Search,
  Star,
  Plus,
  Check,
  Menu,
  BookOpen,
  Shuffle,
  TableProperties,
  Dumbbell,
  UserRound,
  RotateCcw,
  Play,
  Pause,
  SkipBack,
  StepBack,
  StepForward,
  Repeat2,
  Minus,
  Volume2,
  VolumeX,
} from "@lucide/vue";
const glyphs = {
  House,
  Clapperboard,
  SlidersHorizontal,
  ChevronDown,
  ArrowRight,
  ArrowLeft,
  ArrowDown,
  ArrowUpRight,
  X,
  Search,
  Star,
  Plus,
  Check,
  Menu,
  BookOpen,
  Shuffle,
  TableProperties,
  Dumbbell,
  UserRound,
  RotateCcw,
  Play,
  Pause,
  SkipBack,
  StepBack,
  StepForward,
  Repeat2,
  Minus,
  Volume2,
  VolumeX,
};
defineProps({
  name: { type: String, required: true },
  size: { type: Number, default: 17 },
  solid: Boolean,
});
</script>
<template>
  <component
    :is="glyphs[name]"
    :size="size"
    :stroke-width="2"
    :fill="solid ? 'currentColor' : 'none'"
    aria-hidden="true"
    focusable="false"
    class="glyph"
  />
</template>
<style scoped>
.glyph {
  vertical-align: -0.19em;
  display: inline-block;
  flex: none;
  pointer-events: none;
}
</style>
