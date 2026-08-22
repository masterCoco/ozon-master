import { createApp } from 'vue'
import { createRouter, createWebHashHistory } from 'vue-router'
import App from './App.vue'
import Dashboard from './views/Dashboard.vue'
import Sourcing from './views/Sourcing.vue'
import Products from './views/Products.vue'
import Listing from './views/Listing.vue'
import Lightweight from './views/Lightweight.vue'
import Settings from './views/Settings.vue'
import ProfitAnalysis from './views/ProfitAnalysis.vue'
import ProductDiagnosis from './views/ProductDiagnosis.vue'
import OzonAttributes from './views/OzonAttributes.vue'
import AIWorkbench from './views/AIWorkbench.vue'
import ImageToImage from './views/ImageToImage.vue'

const routes = [
  { path: '/', redirect: '/dashboard' },
  { path: '/dashboard', name: 'Dashboard', component: Dashboard, meta: { title: '工作台 · 流程总览' } },
  { path: '/sourcing', name: 'Sourcing', component: Sourcing, meta: { title: '1688选品' } },
  { path: '/products', name: 'Products', component: Products, meta: { title: '商品库' } },
  { path: '/ai-workbench', name: 'AIWorkbench', component: AIWorkbench, meta: { title: 'AI工作台' } },
  { path: '/image-to-image', name: 'ImageToImage', component: ImageToImage, meta: { title: '图改图 · Image to Image' } },
  { path: '/listing', name: 'Listing', component: Listing, meta: { title: 'Ozon上架' } },
  { path: '/lightweight', name: 'Lightweight', component: Lightweight, meta: { title: '轻小件选品' } },
  { path: '/settings', name: 'Settings', component: Settings, meta: { title: '系统设置' } },
  { path: '/profit', name: 'ProfitAnalysis', component: ProfitAnalysis, meta: { title: '利润分析' } },
  { path: '/diagnosis', name: 'ProductDiagnosis', component: ProductDiagnosis, meta: { title: '商品诊断' } },
  { path: '/ozon-attributes/:id', name: 'OzonAttributes', component: OzonAttributes, meta: { title: 'Ozon 属性' } },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

const app = createApp(App)
app.use(router)
app.mount('#app')
