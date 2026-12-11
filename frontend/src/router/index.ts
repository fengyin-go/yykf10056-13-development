import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import SowBoardView from '@/views/SowBoardView.vue'
import SeedClaimView from '@/views/SeedClaimView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/sow-board', name: 'sow-board', component: SowBoardView },
    { path: '/seedclaim', name: 'seedclaim', component: SeedClaimView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
