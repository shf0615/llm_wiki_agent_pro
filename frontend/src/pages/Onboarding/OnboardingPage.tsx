import { useState, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { wikiApi } from '@/api/wiki';
import { sourceApi } from '@/api/source';
import { useWikiStore } from '@/stores/wikiStore';
import { Button } from '@/components/Button';
import { Spinner } from '@/components/Spinner';
import { toast } from '@/components/Toast';
import './Onboarding.css';

interface OnboardingPageProps {
  onComplete?: () => void;
  onSkip?: () => void;
}

const TEMPLATES = [
  {
    id: 'default' as const,
    name: 'Default',
    description: 'General-purpose wiki with entities, concepts, and syntheses.',
  },
  {
    id: 'research' as const,
    name: 'Research',
    description: 'Optimized for academic papers, experiments, and literature reviews.',
  },
  {
    id: 'empty' as const,
    name: 'Empty',
    description: 'Start from scratch with a minimal Schema.md.',
  },
];

const INGEST_STEPS = [
  { label: 'Plan', desc: 'LLM analyzes the source and plans affected pages' },
  { label: 'Draft', desc: 'LLM generates content for each affected page' },
  { label: 'Pending', desc: 'Changes enter review queue for your approval' },
  { label: 'Approve', desc: 'You review diffs and confirm or reject changes' },
];

const SAMPLE_QUESTIONS = [
  'What are the key concepts in my uploaded source?',
  'Summarize the main arguments in 3 sentences.',
  'How does this relate to other pages in my wiki?',
];

export default function OnboardingPage({ onComplete, onSkip }: OnboardingPageProps) {
  const navigate = useNavigate();
  const { addWiki } = useWikiStore();
  const [step, setStep] = useState(0);
  const [wikiName, setWikiName] = useState('');
  const [selectedTemplate, setSelectedTemplate] = useState<'default' | 'research' | 'empty'>('default');
  const [isCreating, setIsCreating] = useState(false);
  const [createdWikiId, setCreatedWikiId] = useState<string | null>(null);
  const [uploadedFile, setUploadedFile] = useState<File | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadedSourceId, setUploadedSourceId] = useState<string | null>(null);
  const [isIngesting, setIsIngesting] = useState(false);
  const [ingestStep, setIngestStep] = useState(0);
  const [sampleQuestion, setSampleQuestion] = useState('');
  const fileInputRef = useRef<HTMLInputElement>(null);
  const dropRef = useRef<HTMLDivElement>(null);
  const [isDragging, setIsDragging] = useState(false);

  const totalSteps = 5;

  const handleCreateWiki = useCallback(async () => {
    if (!wikiName.trim()) {
      toast.error('Please enter a wiki name');
      return;
    }
    setIsCreating(true);
    try {
      const wiki = await wikiApi.createWiki({ name: wikiName.trim(), template: selectedTemplate });
      addWiki(wiki);
      setCreatedWikiId(wiki.id);
      toast.success(`Wiki "${wiki.name}" created`);
      setStep(2);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to create wiki');
    } finally {
      setIsCreating(false);
    }
  }, [wikiName, selectedTemplate, addWiki]);

  const handleFileSelect = useCallback(
    async (file: File) => {
      if (!createdWikiId) return;
      setUploadedFile(file);
      setIsUploading(true);
      try {
        const source = await sourceApi.uploadSource(createdWikiId, file);
        setUploadedSourceId(source.id);
        toast.success(`Uploaded "${file.name}"`);
        setStep(3);
      } catch (err) {
        toast.error(err instanceof Error ? err.message : 'Failed to upload source');
        setUploadedFile(null);
      } finally {
        setIsUploading(false);
      }
    },
    [createdWikiId]
  );

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setIsDragging(false);
      const file = e.dataTransfer.files[0];
      if (file) handleFileSelect(file);
    },
    [handleFileSelect]
  );

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  }, []);

  const handleSimulateIngest = useCallback(async () => {
    if (!createdWikiId || !uploadedSourceId) return;
    setIsIngesting(true);
    setIngestStep(0);

    // Simulate step progression
    for (let i = 0; i < INGEST_STEPS.length; i++) {
      setIngestStep(i);
      await new Promise((r) => setTimeout(r, 1200));
    }

    setIsIngesting(false);
    setStep(4);
  }, [createdWikiId, uploadedSourceId]);

  const handleFinish = useCallback(() => {
    if (createdWikiId) {
      navigate(`/wikis/${createdWikiId}`);
    }
    onComplete?.();
  }, [createdWikiId, navigate, onComplete]);

  const handleSkip = useCallback(() => {
    onSkip?.();
  }, [onSkip]);

  const renderStepContent = () => {
    switch (step) {
      case 0:
        return (
          <div className="onboarding-step">
            <div className="onboarding-welcome">
              <div className="onboarding-icon">📚</div>
              <h2 className="onboarding-step-title">Welcome to LLM Wiki</h2>
              <p className="onboarding-step-desc">
                LLM Wiki is a knowledge compiler that helps you build a persistent, structured,
                and compounding personal knowledge base with LLM assistance.
              </p>
              <div className="onboarding-features">
                <div className="onboarding-feature">
                  <span className="onboarding-feature-icon">🧠</span>
                  <div>
                    <strong>LLM-Powered Ingest</strong>
                    <p>Upload sources and let LLM extract entities, concepts, and relationships.</p>
                  </div>
                </div>
                <div className="onboarding-feature">
                  <span className="onboarding-feature-icon">🔗</span>
                  <div>
                    <strong>Connected Knowledge</strong>
                    <p>Pages are automatically cross-referenced, forming a browsable knowledge graph.</p>
                  </div>
                </div>
                <div className="onboarding-feature">
                  <span className="onboarding-feature-icon">✅</span>
                  <div>
                    <strong>Human-in-the-Loop</strong>
                    <p>All LLM changes go through your review before being committed to the wiki.</p>
                  </div>
                </div>
              </div>
            </div>
            <div className="onboarding-step-actions">
              <Button variant="secondary" onClick={handleSkip}>
                Skip for now
              </Button>
              <Button onClick={() => setStep(1)}>Get Started</Button>
            </div>
          </div>
        );

      case 1:
        return (
          <div className="onboarding-step">
            <h2 className="onboarding-step-title">Create Your First Wiki</h2>
            <p className="onboarding-step-desc">
              A wiki is an isolated knowledge domain. You can create multiple wikis for different topics.
            </p>

            <div className="onboarding-form">
              <label className="onboarding-label">Wiki Name</label>
              <input
                type="text"
                className="onboarding-input"
                value={wikiName}
                onChange={(e) => setWikiName(e.target.value)}
                placeholder="e.g., AI Research, Personal Health..."
                onKeyDown={(e) => e.key === 'Enter' && handleCreateWiki()}
              />
            </div>

            <div className="onboarding-templates">
              <label className="onboarding-label">Choose a Template</label>
              <div className="onboarding-template-grid">
                {TEMPLATES.map((t) => (
                  <button
                    key={t.id}
                    className={`onboarding-template-card ${selectedTemplate === t.id ? 'selected' : ''}`}
                    onClick={() => setSelectedTemplate(t.id)}
                  >
                    <div className="onboarding-template-name">{t.name}</div>
                    <div className="onboarding-template-desc">{t.description}</div>
                  </button>
                ))}
              </div>
            </div>

            <div className="onboarding-step-actions">
              <Button variant="secondary" onClick={() => setStep(0)}>
                Back
              </Button>
              <Button onClick={handleCreateWiki} isLoading={isCreating}>
                Create Wiki
              </Button>
            </div>
          </div>
        );

      case 2:
        return (
          <div className="onboarding-step">
            <h2 className="onboarding-step-title">Upload Your First Source</h2>
            <p className="onboarding-step-desc">
              Sources are the raw materials of your wiki. Upload a PDF, Markdown, TXT, or image file.
            </p>

            <div
              ref={dropRef}
              className={`onboarding-dropzone ${isDragging ? 'dragging' : ''} ${uploadedFile ? 'has-file' : ''}`}
              onDrop={handleDrop}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onClick={() => fileInputRef.current?.click()}
            >
              <input
                ref={fileInputRef}
                type="file"
                className="onboarding-file-input"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) handleFileSelect(file);
                }}
                accept=".pdf,.md,.txt,.png,.jpg,.jpeg"
              />
              {uploadedFile ? (
                <div className="onboarding-file-info">
                  <span className="onboarding-file-icon">📄</span>
                  <span className="onboarding-file-name">{uploadedFile.name}</span>
                  <span className="onboarding-file-size">
                    {(uploadedFile.size / 1024).toFixed(1)} KB
                  </span>
                </div>
              ) : (
                <>
                  <span className="onboarding-dropzone-icon">📁</span>
                  <p className="onboarding-dropzone-text">
                    Drag and drop a file here, or click to browse
                  </p>
                  <p className="onboarding-dropzone-hint">
                    Supports PDF, Markdown, TXT, PNG, JPG (max 50MB)
                  </p>
                </>
              )}
            </div>

            {isUploading && (
              <div className="onboarding-uploading">
                <Spinner size="sm" />
                <span>Uploading...</span>
              </div>
            )}

            <div className="onboarding-step-actions">
              <Button variant="secondary" onClick={() => setStep(1)}>
                Back
              </Button>
              <Button
                onClick={() => setStep(3)}
                disabled={!uploadedSourceId}
              >
                Continue
              </Button>
            </div>
          </div>
        );

      case 3:
        return (
          <div className="onboarding-step">
            <h2 className="onboarding-step-title">Ingest Workflow</h2>
            <p className="onboarding-step-desc">
              Ingest is the core process that transforms your sources into structured wiki pages.
              Here is how it works:
            </p>

            <div className="onboarding-ingest-flow">
              {INGEST_STEPS.map((s, i) => (
                <div
                  key={s.label}
                  className={`onboarding-ingest-step ${i < ingestStep ? 'done' : ''} ${i === ingestStep && isIngesting ? 'active' : ''}`}
                >
                  <div className="onboarding-ingest-step-number">
                    {i < ingestStep ? '✓' : i + 1}
                  </div>
                  <div className="onboarding-ingest-step-content">
                    <div className="onboarding-ingest-step-label">{s.label}</div>
                    <div className="onboarding-ingest-step-desc">{s.desc}</div>
                  </div>
                  {i < INGEST_STEPS.length - 1 && (
                    <div className="onboarding-ingest-step-arrow">→</div>
                  )}
                </div>
              ))}
            </div>

            {isIngesting && (
              <div className="onboarding-ingest-progress">
                <div className="onboarding-ingest-progress-bar">
                  <div
                    className="onboarding-ingest-progress-fill"
                    style={{ width: `${((ingestStep + 1) / INGEST_STEPS.length) * 100}%` }}
                  />
                </div>
                <p className="onboarding-ingest-progress-label">
                  Simulating {INGEST_STEPS[ingestStep]?.label}...
                </p>
              </div>
            )}

            <div className="onboarding-step-actions">
              <Button variant="secondary" onClick={() => setStep(2)}>
                Back
              </Button>
              {!isIngesting && ingestStep === 0 ? (
                <Button onClick={handleSimulateIngest}>Simulate Ingest</Button>
              ) : !isIngesting ? (
                <Button onClick={() => setStep(4)}>Continue</Button>
              ) : null}
            </div>
          </div>
        );

      case 4:
        return (
          <div className="onboarding-step">
            <div className="onboarding-welcome">
              <div className="onboarding-icon">🎉</div>
              <h2 className="onboarding-step-title">You are All Set!</h2>
              <p className="onboarding-step-desc">
                Your wiki is ready. Try asking a question to see how LLM Wiki retrieves and synthesizes
                knowledge from your pages.
              </p>
            </div>

            <div className="onboarding-query-section">
              <label className="onboarding-label">Try a sample question:</label>
              <div className="onboarding-sample-questions">
                {SAMPLE_QUESTIONS.map((q) => (
                  <button
                    key={q}
                    className={`onboarding-sample-question ${sampleQuestion === q ? 'selected' : ''}`}
                    onClick={() => setSampleQuestion(q)}
                  >
                    {q}
                  </button>
                ))}
              </div>
              <textarea
                className="onboarding-textarea"
                value={sampleQuestion}
                onChange={(e) => setSampleQuestion(e.target.value)}
                placeholder="Or type your own question..."
                rows={3}
              />
            </div>

            <div className="onboarding-step-actions">
              <Button variant="secondary" onClick={() => setStep(3)}>
                Back
              </Button>
              <Button onClick={handleFinish}>Go to Wiki</Button>
            </div>
          </div>
        );

      default:
        return null;
    }
  };

  return (
    <div className="onboarding-page">
      <div className="onboarding-container">
        {/* Progress */}
        <div className="onboarding-progress">
          <div className="onboarding-progress-track">
            {Array.from({ length: totalSteps }).map((_, i) => (
              <div
                key={i}
                className={`onboarding-progress-dot ${i <= step ? 'active' : ''} ${i < step ? 'done' : ''}`}
              />
            ))}
          </div>
          <div className="onboarding-progress-label">
            Step {step + 1} of {totalSteps}
          </div>
        </div>

        {/* Step content */}
        {renderStepContent()}
      </div>
    </div>
  );
}
