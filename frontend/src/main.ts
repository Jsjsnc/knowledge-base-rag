import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from './App.vue'
import { createAppRouter } from './router'
import { useAuthStore } from './stores/auth'
import './styles/main.css'

async function bootstrap(): Promise<void> {
  const app = createApp(App)
  const pinia = createPinia()

  app.use(pinia)
  await useAuthStore(pinia).initialize()

  const router = createAppRouter()
  app.use(router)
  app.mount('#app')
}

void bootstrap()
