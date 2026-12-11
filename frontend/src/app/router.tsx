import { createBrowserRouter } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell'
import { PendingPage } from '../components/ui/PendingPage'
import { AssistantPage } from '../features/assistant/AssistantPage'
import { DashboardPage } from '../features/dashboard/DashboardPage'

const pendingRoutes = [
  { path: 'assets', title: 'Asset Inventory' },
  { path: 'discovery', title: 'Infrastructure Discovery' },
  { path: 'network', title: 'Network Infrastructure' },
  { path: 'compute', title: 'Compute Infrastructure' },
  { path: 'workloads', title: 'Workloads' },
  { path: 'applications', title: 'Applications' },
  { path: 'topology', title: 'Infrastructure Topology' },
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
