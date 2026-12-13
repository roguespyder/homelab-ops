import { NetworkPage } from '../features/operations/NetworkPage'
import { Discovery, RunPage } from '../features/operations/Discovery'
import { History } from '../features/operations/History'
import { createBrowserRouter } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell'
import { PendingPage } from '../components/ui/PendingPage'
import { AssistantPage } from '../features/assistant/AssistantPage'
import { DashboardPage } from '../features/dashboard/DashboardPage'

const pendingRoutes = [
  { path: 'metrics', title: 'Metrics' },
  { path: 'alerts', title: 'Alerts' },
  { path: 'events', title: 'Infrastructure Events' },
  { path: 'integrations', title: 'Integrations' },
  { path: 'settings', title: 'Settings' },
]

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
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
      { path: 'network', element: <NetworkPage /> },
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
      { path: 'discovery', element: <Discovery /> },
      { path: 'history', element: <History /> },
      { path: 'history/:id', element: <RunPage /> },
      {
        index: true,
        element: <DashboardPage />,
      },
      {
        path: 'assistant',
        element: <AssistantPage />,
      },
      ...pendingRoutes.map(({ path, title }) => ({
        path,
        element: <PendingPage title={title} />,
      })),
      {
        path: '*',
        element: <PendingPage title="Page Not Found" />,
      },
    ],
  },
])
