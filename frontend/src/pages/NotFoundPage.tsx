import { Link } from "react-router";

import { PageHeader } from "../components/ui";

export default function NotFoundPage() {
  return (
    <div>
      <PageHeader title="Page not found" subtitle="The page you asked for does not exist." />
      <Link to="/" className="font-medium text-pitch-800 underline">
        Back to the home page
      </Link>
    </div>
  );
}
