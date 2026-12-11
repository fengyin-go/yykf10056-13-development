<template>
  <section class="page sow-board-page">
    <header class="page-head">
      <div>
        <h2>可播农时看板</h2>
        <p class="page-desc">
          农时编排按作物登记起止日期后，田间领种人在这里查看按作物阶段和田块呈现的可播窗口，
          领取作业并取得播种受领联，再到「播种记录」凭原联确认实播。
        </p>
      </div>
    </header>
    <SowBoardPanel />
  </section>
</template>

<script setup lang="ts">
import SowBoardPanel from '@/components/SowBoardPanel.vue'
</script>
