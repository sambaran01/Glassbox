import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Logo } from "../components/Logo";
import { ArrowUpRight, Menu, X } from "../components/icons";
import { Button, Tabs, TabsContent, TabsList, TabsTrigger } from "../components/ui";
import "./landing.css";

const views = [
  {
    id: "overview",
    label: "Dataset overview",
    caption: "Bike Sharing workspace capture. The dataset profile and its Decision Ledger appear together.",
    alt: "Glassbox Bike Sharing workspace showing the dataset profile and Decision Ledger evidence.",
  },
  {
    id: "leakage",
    label: "Leakage evidence",
    caption: "A pre-training scan. Supported, unsupported, and incomplete checks remain distinct.",
    alt: "Glassbox leakage scan showing an approved plan, a pre-training scan, and incomplete coverage.",
  },
  {
    id: "ledger",
    label: "Decision Ledger",
    caption: "A recorded decision explains why Bike Sharing demand-count columns were excluded for this target.",
    alt: "Glassbox Decision Ledger record explaining an exclusion decision for Bike Sharing features.",
  },
  {
    id: "training",
    label: "Training execution",
    caption: "A completed local acceptance run. Runtime and sampled memory belong to this run only.",
    alt: "Glassbox training execution record with run-specific duration, sampled memory, and evaluation details.",
  },
  {
    id: "code",
    label: "Generated code",
    caption: "A recorded experiment package exposes its generated training script and checksummed files.",
    alt: "Glassbox experiment artifact view with generated training script, package files, and hashes.",
  },
  {
    id: "models",
    label: "Model results",
    caption: "Recorded synthetic-fixture results. These are not a general performance claim.",
    alt: "Glassbox model comparison table showing run status, runtime, sampled memory, and recorded metrics.",
  },
];

const workflow = [
  ["Profile", "Inspect schema, quality, and distributions."],
  ["Review", "Examine leakage evidence and alternatives."],
  ["Approve", "Freeze the training plan before execution."],
  ["Execute", "Run the generated training script."],
  ["Evaluate", "Inspect held-out results and diagnostics."],
  ["Verify", "Check package identity and export artifacts."],
];

function Reveal({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section data-reveal className={className}>{children}</section>;
}

export default function LandingPage() {
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const targets = document.querySelectorAll<HTMLElement>(".landing [data-reveal]");
    if (
      (typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) ||
      !("IntersectionObserver" in window)
    ) return;

    const observer = new IntersectionObserver(entries => entries.forEach(entry => {
      if (entry.isIntersecting) {
        entry.target.classList.add("is-revealed");
        observer.unobserve(entry.target);
      }
    }), { threshold: 0.12 });

    targets.forEach(target => {
      target.classList.add("reveal-pending");
      observer.observe(target);
    });
    return () => observer.disconnect();
  }, []);

  const close = () => setMenuOpen(false);

  return (
    <div className="landing">
      <header className="landing-nav landing-container">
        <Link to="/welcome" aria-label="Glassbox home"><Logo /></Link>
        <Button
          className="landing-menu-toggle"
          variant="quiet"
          aria-label={menuOpen ? "Close menu" : "Open menu"}
          aria-expanded={menuOpen}
          aria-controls="public-navigation"
          onClick={() => setMenuOpen(!menuOpen)}
        >
          {menuOpen ? <X /> : <Menu />}
        </Button>
        <nav
          id="public-navigation"
          className={menuOpen ? "is-open" : ""}
          aria-label="Public navigation"
          onKeyDown={event => { if (event.key === "Escape") close(); }}
        >
          <a href="#workflow" onClick={close}>Workflow</a>
          <a href="#evidence" onClick={close}>Evidence</a>
          <a href="#benchmarks" onClick={close}>Benchmarks</a>
          <Link to="/documentation" onClick={close}>Documentation</Link>
          <Link className="landing-button nav-cta" to="/workspace" onClick={close}>Workspace <ArrowUpRight size={16} /></Link>
        </nav>
      </header>

      <main id="main-content">
        <section className="landing-hero" aria-labelledby="landing-title">
          <div className="landing-container hero-layout">
            <div className="hero-copy">
              <h1 id="landing-title">Every AutoML decision, in view.</h1>
              <p className="hero-description">
                Glassbox profiles tabular data, records each training choice, and packages the generated script with its results.
              </p>
              <div className="landing-actions">
                <Link className="landing-button" to="/workspace">Open workspace <ArrowUpRight size={18} /></Link>
                <a className="landing-text-link" href="#evidence">See the evidence</a>
              </div>
              <p className="hero-note">
                Hosted demo limits are explicit: training, generated-code execution, prediction, Failure Lab, Model Comparison, and Improvement Advisor submissions remain disabled until a stronger execution boundary is available.
              </p>
            </div>

            <figure className="hero-preview" data-ui="workspace-capture">
              <a href="/brand/product-overview.webp" target="_blank" rel="noreferrer" aria-label="Open full-size Bike Sharing workspace capture">
                <img
                  src="/brand/product-overview.webp"
                  alt="Glassbox Bike Sharing workspace showing the dataset profile and Decision Ledger evidence."
                  width="1440"
                  height="1000"
                  loading="eager"
                />
              </a>
              <figcaption>
                <span>Bike Sharing workspace</span>
                <span>17,379 rows · 17 columns · recorded capture</span>
              </figcaption>
            </figure>
          </div>
        </section>

        <Reveal className="workflow-section">
          <div className="landing-container">
            <div className="section-heading">
              <h2 id="workflow">From data to a verifiable artifact</h2>
              <p>Automatic choices stay connected to their evidence, approval, execution, and exported package.</p>
            </div>
            <ol className="workflow-list" aria-label="Glassbox workflow">
              {workflow.map(([title, description]) => (
                <li key={title}>
                  <h3>{title}</h3>
                  <p>{description}</p>
                </li>
              ))}
            </ol>
          </div>
        </Reveal>

        <Reveal className="showcase-section">
          <div className="landing-container" id="evidence">
            <div className="section-heading showcase-heading">
              <div>
                <h2>See the evidence,<br />not only the score.</h2>
              </div>
              <p>These are real Glassbox captures. Each caption states what the record covers and where its evidence stops.</p>
            </div>
            <Tabs defaultValue="overview" className="product-tabs">
              <TabsList aria-label="Glassbox evidence captures">
                {views.map(view => <TabsTrigger value={view.id} key={view.id}>{view.label}</TabsTrigger>)}
              </TabsList>
              {views.map(view => (
                <TabsContent value={view.id} key={view.id}>
                  <figure className="product-frame" data-ui="workspace-capture">
                    <div className="product-chrome">
                      <span>Glassbox workspace</span>
                      <span>{view.label}</span>
                    </div>
                    <a href={`/brand/product-${view.id}.webp`} target="_blank" rel="noreferrer" aria-label={`Open full-size ${view.label} capture`}>
                      <img src={`/brand/product-${view.id}.webp`} alt={view.alt} width="1440" height="1000" loading="lazy" />
                    </a>
                    <figcaption>{view.caption}</figcaption>
                  </figure>
                </TabsContent>
              ))}
            </Tabs>
          </div>
        </Reveal>

        <Reveal className="proof-section">
          <div className="landing-container proof-layout">
            <div className="proof-story">
              <h2>A signal is not a verdict.</h2>
              <p className="proof-dataset">Bike Sharing <span>17,379 rows · 17 columns</span></p>
              <code className="proof-equation">cnt = casual + registered</code>
              <p>
                A pre-training scan reported this arithmetic relationship. It may reveal target reconstruction when both counts are known at prediction time; the scan did not establish that timing, and split and pipeline checks were unsupported.
              </p>
              <a className="landing-text-link" href="https://github.com/sambaran01/Glassbox/blob/main/docs/leakage-engine.md" target="_blank" rel="noreferrer">
                Read the evidence record <ArrowUpRight size={16} />
              </a>
            </div>

            <div className="benchmark-story" id="benchmarks">
              <h2>Results with their context.</h2>
              <ul className="benchmark-list">
                <li>Adult Income</li>
                <li>Bike Sharing</li>
                <li>Bank Marketing · pre-call</li>
                <li>Covertype</li>
              </ul>
              <p>
                The report records matching data splits, metrics, wall time, sampled process memory, leakage review, and failures. It covers one host and one seed; Covertype has 581,012 rows, so it does not establish real-data performance at one or two million rows.
              </p>
              <a className="landing-text-link" href="https://github.com/sambaran01/Glassbox/blob/main/docs/audits/real-world-ml-benchmarks-v1.0.md" target="_blank" rel="noreferrer">
                Read the benchmark report <ArrowUpRight size={16} />
              </a>
            </div>
          </div>
        </Reveal>

        <Reveal className="limits-section">
          <div className="landing-container limits-layout">
            <div>
              <h2>Know the demo limits.</h2>
            </div>
            <div>
              <p>
                The hosted demo supports dataset upload, profiling, EDA, and plan review. Training and generated-code execution remain disabled; prediction, Failure Lab, Model Comparison, and Improvement Advisor submissions are restricted with them. The complete workflow remains available in trusted local or private deployments.
              </p>
              <p>
                Glassbox monitors generated training processes, but that watchdog is not an operating-system security sandbox. Do not use the hosted demo for untrusted code or sensitive datasets.
              </p>
              <Link className="landing-text-link" to="/documentation">Read the deployment and security notes <ArrowUpRight size={16} /></Link>
            </div>
          </div>
        </Reveal>

        <section className="final-cta landing-container">
          <div>
            <h2>Keep the evidence<br />with the model.</h2>
          </div>
          <div className="final-actions">
            <Link className="landing-button" to="/workspace">Open workspace <ArrowUpRight size={18} /></Link>
            <Link className="landing-text-link" to="/documentation">Read the documentation</Link>
          </div>
        </section>
      </main>

      <footer className="landing-footer landing-container">
        <Link to="/welcome" aria-label="Glassbox home"><Logo /></Link>
        <p>Tabular AutoML with a visible record from dataset review to reproducible artifacts.</p>
        <div>
          <Link to="/documentation">Documentation</Link>
          <a href="https://github.com/sambaran01/Glassbox" target="_blank" rel="noreferrer">Source <ArrowUpRight size={14} /></a>
          <span className="icon-attribution">Uicons by <a href="https://www.flaticon.com/uicons">Flaticon</a></span>
        </div>
      </footer>
    </div>
  );
}
