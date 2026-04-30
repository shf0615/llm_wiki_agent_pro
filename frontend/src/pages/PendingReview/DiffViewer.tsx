import { useMemo } from 'react';

export type DiffOperation = 'create' | 'update' | 'delete';

interface DiffLine {
  type: 'header' | 'add' | 'remove' | 'context' | 'info';
  content: string;
  lineNumOld?: number;
  lineNumNew?: number;
}

interface DiffViewerProps {
  diffContent: string;
  operationType: DiffOperation;
  className?: string;
}

function parseUnifiedDiff(diff: string): DiffLine[] {
  const lines = diff.split('\n');
  const result: DiffLine[] = [];
  let oldLineNum = 0;
  let newLineNum = 0;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];

    if (line.startsWith('---') || line.startsWith('+++')) {
      result.push({ type: 'header', content: line });
      continue;
    }

    if (line.startsWith('@@')) {
      const match = line.match(/@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
      if (match) {
        oldLineNum = parseInt(match[1], 10);
        newLineNum = parseInt(match[2], 10);
      }
      result.push({ type: 'info', content: line });
      continue;
    }

    if (line.startsWith('+')) {
      result.push({
        type: 'add',
        content: line.slice(1),
        lineNumNew: newLineNum++,
      });
    } else if (line.startsWith('-')) {
      result.push({
        type: 'remove',
        content: line.slice(1),
        lineNumOld: oldLineNum++,
      });
    } else if (line.startsWith('\\')) {
      result.push({ type: 'info', content: line });
    } else {
      result.push({
        type: 'context',
        content: line,
        lineNumOld: oldLineNum++,
        lineNumNew: newLineNum++,
      });
    }
  }

  return result;
}

function parseCreateOrDelete(content: string, operation: 'create' | 'delete'): DiffLine[] {
  const lines = content.split('\n');
  return lines.map((line) => ({
    type: operation === 'create' ? ('add' as const) : ('remove' as const),
    content: line,
  }));
}

const lineTypeStyles: Record<DiffLine['type'], string> = {
  header: 'bg-gray-100 text-gray-700 font-mono text-xs',
  info: 'bg-blue-50 text-blue-700 font-mono text-xs',
  add: 'bg-green-50',
  remove: 'bg-red-50',
  context: '',
};

const linePrefixStyles: Record<DiffLine['type'], string> = {
  header: '',
  info: '',
  add: 'text-green-700',
  remove: 'text-red-700',
  context: 'text-gray-400',
};

const linePrefix: Record<DiffLine['type'], string> = {
  header: '',
  info: '',
  add: '+',
  remove: '-',
  context: ' ',
};

export const DiffViewer: React.FC<DiffViewerProps> = ({
  diffContent,
  operationType,
  className = '',
}) => {
  const lines = useMemo(() => {
    if (operationType === 'create' || operationType === 'delete') {
      return parseCreateOrDelete(diffContent, operationType);
    }
    return parseUnifiedDiff(diffContent);
  }, [diffContent, operationType]);

  const title = operationType === 'create'
    ? 'New file'
    : operationType === 'delete'
    ? 'File to be deleted'
    : 'Changes';

  const titleColor = operationType === 'create'
    ? 'text-green-700 bg-green-50'
    : operationType === 'delete'
    ? 'text-red-700 bg-red-50'
    : 'text-gray-700 bg-gray-50';

  return (
    <div className={`border border-gray-200 rounded-lg overflow-hidden ${className}`}>
      <div className={`px-4 py-2 text-sm font-medium border-b border-gray-200 ${titleColor}`}>
        {title}
      </div>
      <div className="overflow-x-auto bg-white">
        <table className="w-full text-sm font-mono">
          <tbody>
            {lines.map((line, idx) => (
              <tr key={idx} className={lineTypeStyles[line.type]}>
                <td className="w-8 text-right pr-2 text-gray-400 select-none text-xs py-0.5">
                  {line.lineNumOld ?? ''}
                </td>
                <td className="w-8 text-right pr-2 text-gray-400 select-none text-xs py-0.5">
                  {line.lineNumNew ?? ''}
                </td>
                <td className="w-4 text-center select-none text-xs py-0.5">
                  <span className={linePrefixStyles[line.type]}>
                    {linePrefix[line.type]}
                  </span>
                </td>
                <td className="pl-1 whitespace-pre py-0.5">
                  {line.content || ' '}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default DiffViewer;
