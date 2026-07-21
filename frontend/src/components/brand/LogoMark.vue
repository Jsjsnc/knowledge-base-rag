<script setup lang="ts">
withDefaults(defineProps<{ size?: number }>(), { size: 38 })
</script>

<template>
  <div class="logo-mark" :style="{ width: `${size}px`, height: `${size}px` }" aria-hidden="true">
    <svg viewBox="0 0 40 40" fill="none">
      <path d="M11 10.5h11.5a7 7 0 0 1 0 14H17" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" />
      <path d="M11 10.5v19M11 20h10.5a7 7 0 0 1 0 14H11" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" />
      <circle cx="29.5" cy="9.5" r="2.3" class="logo-mark__node" />
    </svg>
  </div>
</template>

<style scoped>
.logo-mark {
  position: relative;
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  overflow: hidden;
  color: white;
  border: 1px solid rgb(255 255 255 / 18%);
  border-radius: 11px;
  background:
    radial-gradient(circle at 78% 18%, rgb(125 211 252 / 72%), transparent 24%),
    linear-gradient(145deg, #5268f5 4%, #5c4ae2 52%, #242c79 100%);
  box-shadow: 0 9px 24px rgb(65 72 190 / 28%), inset 0 1px rgb(255 255 255 / 24%);
}

svg {
  width: 76%;
  height: 76%;
  filter: drop-shadow(0 2px 4px rgb(18 22 64 / 26%));
}

.logo-mark__node {
  fill: #a7f3d0;
  stroke: rgb(255 255 255 / 74%);
  stroke-width: 0.8;
}
</style>
