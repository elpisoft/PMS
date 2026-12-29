import { Component, type ErrorInfo, type ReactNode } from 'react';
import { useLocation } from 'react-router-dom';
import { isChunkLoadError } from './chunkLoadRecovery';

interface BoundaryProps {
  children: ReactNode;
  resetKey: string;
}

interface BoundaryState {
  error: Error | null;
  resetKey: string;
}

/**
 * Catches only chunk-load errors (A2-2). Any other error is thrown again, so
 * ordinary application errors behave exactly as they did before this boundary.
 * The error clears when the route changes.
 */
class ChunkErrorBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { error: null, resetKey: this.props.resetKey };

  static getDerivedStateFromError(error: Error): Partial<BoundaryState> {
    return { error };
  }

  static getDerivedStateFromProps(props: BoundaryProps, state: BoundaryState): Partial<BoundaryState> | null {
    if (props.resetKey !== state.resetKey) return { error: null, resetKey: props.resetKey };
    return null;
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    if (isChunkLoadError(error)) {
      console.error('Page code could not be loaded after one automatic reload.', error, info.componentStack);
    }
  }

  render() {
    const { error } = this.state;
    if (error && !isChunkLoadError(error)) throw error;
    if (error) return <ChunkLoadErrorScreen />;
    return this.props.children;
  }
}

const ChunkLoadErrorScreen = () => (
  <div className="min-h-screen flex items-center justify-center bg-linear-to-br from-sky-50 to-blue-50 px-6" role="alert">
    <div className="max-w-md text-center">
      <h1 className="text-2xl font-bold text-gray-900">This page couldn't load</h1>
      <p className="text-gray-600 mt-2">
        Malasakit may have been updated, or your connection was interrupted. Reload the page to get the latest version.
      </p>
      <button
        type="button"
        onClick={() => window.location.reload()}
        className="mt-6 inline-flex items-center rounded-xl bg-sky-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-sky-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-offset-2"
      >
        Reload page
      </button>
    </div>
  </div>
);

/** Error boundary for lazily loaded routes; resets when the path changes. */
export const RouteChunkBoundary = ({ children }: { children: ReactNode }) => {
  const { pathname } = useLocation();
  return <ChunkErrorBoundary resetKey={pathname}>{children}</ChunkErrorBoundary>;
};
