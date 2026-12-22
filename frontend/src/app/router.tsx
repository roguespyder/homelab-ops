import { History } from '../features/operations/History'
import { createBrowserRouter } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell'
import { DashboardPage } from '../features/dashboard/DashboardPage'
import { PendingPage } from '../components/ui/PendingPage'

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      {
        path: 'alerts',
        lazy: async () => ({
          Component: (await import('../features/observability/Alerts')).Alerts,
        }),
      },
      {
        path: 'metrics',
        lazy: async () => ({
          Component: (await import('../features/observability/Metrics'))
            .Metrics,
        }),
      },
      {
        path: 'workloads',
        lazy: async () => ({
          Component: (await import('../features/operations/Resources'))
            .Workloads,
        }),
      },
      {
        path: 'applications',
        lazy: async () => ({
          Component: (await import('../features/operations/Resources'))
            .Applications,
        }),
      },
      {
        path: 'compute',
        lazy: async () => ({
          Component: (await import('../features/operations/Compute')).Compute,
        }),
      },
      {
        path: 'network',
        lazy: async () => ({
          Component: (await import('../features/operations/NetworkPage'))
            .NetworkPage,
        }),
      },
      {
        path: 'network-discovery',
        lazy: async () => ({
          Component: (await import('../features/operations/NetworkDiscovery')).NetworkDiscovery,
        }),
      },
      {
        path: 'topology',
        lazy: async () => ({
          Component: (await import('../features/operations/TopologyPage'))
            .TopologyPage,
        }),
      },
      {
        path: 'assets',
        lazy: async () => ({
          Component: (await import('../features/operations/Inventory'))
            .Inventory,
        }),
      },
      {
        path: 'assets/:id',
        lazy: async () => ({
          Component: (await import('../features/operations/Inventory'))
            .AssetDetails,
        }),
      },
      {
        path: 'discovery',
        lazy: async () => ({
          Component: (await import('../features/operations/Discovery'))
            .Discovery,
        }),
      },
      { path: 'history', element: <History /> },
      {
        path: 'events',
        lazy: async () => ({ Component: (await import('../features/operations/Events')).Events }),
      },
      {
        path: 'integrations',
        lazy: async () => ({ Component: (await import('../features/operations/Integrations')).Integrations }),
      },
      {
        path: 'history/:id',
        lazy: async () => ({
          Component: (await import('../features/operations/Discovery')).RunPage,
        }),
      },
      {
        index: true,
        element: <DashboardPage />,
      },
      {
        path: 'assistant',
        lazy: async () => ({
          Component: (await import('../features/assistant/AssistantPage'))
            .AssistantPage,
        }),
      },
      {
        path: 'settings',
        lazy: async () => ({
          Component: (await import('../features/assistant/ProviderSettings')).ProviderSettings,
        }),
      },
      {
        path: '*',
        element: <PendingPage title="Page Not Found" />,
      },
    ],
  },
])
