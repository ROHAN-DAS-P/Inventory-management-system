// Layout for the (auth) route group: login, signup and accept-invite are shown as a
// centred card without the sidebar.

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <div className="w-full max-w-md">
        <div className="mb-6 text-center">
          <p className="text-2xl font-bold text-indigo-700">StockPilot</p>
          <p className="text-sm text-gray-500">Multi-tenant stock management</p>
        </div>
        <div className="card p-6">{children}</div>
      </div>
    </div>
  );
}
