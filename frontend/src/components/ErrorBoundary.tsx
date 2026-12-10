import React from 'react';

type State = { failed: boolean };

/**
 * Last line of defence: a render error (or a code chunk that no longer exists after a
 * new deploy) shows a way back instead of a blank screen.
 */
export default class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="fixed inset-0 bg-yellow-400 flex flex-col items-center justify-center gap-6 p-6 font-sans text-center">
        <h1 className="text-4xl font-black italic uppercase tracking-tighter text-black">Eish!</h1>
        <p className="text-sm font-black uppercase tracking-widest text-black/70">Something went wrong. Reload to carry on.</p>
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="bg-black text-white px-8 py-4 rounded-full font-black italic uppercase border-2 border-white shadow-[4px_4px_0_0_rgba(0,0,0,1)]"
        >
          Reload
        </button>
      </div>
    );
  }
}
