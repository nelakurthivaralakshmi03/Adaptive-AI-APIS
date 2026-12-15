import unittest

from app.services.syllabus_extraction import extract_syllabus_structure


class SyllabusExtractionTests(unittest.TestCase):
    def test_wrapped_topics_and_outcomes(self):
        source = (
            "Unt I: Foundations 10 Periods\n"
            "Introduction to Prompt Engineering, Language Models: How Did We Get Here?, Early Language\n"
            "Models, GPT Enters the Scene, What Are LLMs?, Human Thought\f"
            "Versus LLM Processing, Designing LLM\nApplications\n"
            "Unit Learning Outcomes: At the end of this unt, the students will be able to:\n"
            "1. Explain the evolution\nof language models.\n"
            "2, Identify tokenization effects.\n"
        )
        result = extract_syllabus_structure(source)
        self.assertEqual(result["full_text"], source)
        unit, = result["units"]
        self.assertEqual(unit["period_count"], 10)
        self.assertEqual(unit["topics"], [
            "Introduction to Prompt Engineering",
            "Language Models: How Did We Get Here?",
            "Early Language Models",
            "GPT Enters the Scene",
            "What Are LLMs?",
            "Human Thought Versus LLM Processing",
            "Designing LLM Applications",
        ])
        self.assertEqual(unit["learning_outcomes"], [
            "Explain the evolution of language models.",
            "Identify tokenization effects.",
        ])

    def test_unit_number_inference_and_quarantine(self):
        result = extract_syllabus_structure(
            "Unit IV: Applications\nWorkflows\n"
            "Unit §: Evaluation 10 Periods\nMetrics\n"
            "Unit @: Unknown 10 Periods\nUnassigned topic\n"
            "Unit 7: Follow-up\nAdvanced Metrics"
        )
        self.assertEqual([unit["unit_number"] for unit in result["units"]], [4, 5, 7])
        self.assertEqual(result["units"][1]["topics"], ["Metrics"])
        self.assertIn("unit_heading_review", [item["kind"] for item in result["findings"]])

    def test_titles_can_contain_commas_and_topics_are_deduplicated(self):
        result = extract_syllabus_structure(
            "Unit 1\n10 Periods\n"
            "Research, Design, and Evaluation; Retrieval (Dense, Sparse); Retrieval (Dense, Sparse)\n"
            "- Models, Tools and Workflows\n- Unit Testing"
        )
        self.assertEqual(result["units"][0]["topics"], [
            "Research, Design, and Evaluation",
            "Retrieval (Dense, Sparse)",
            "Models, Tools and Workflows",
            "Unit Testing",
        ])

    def test_ambiguous_comma_is_reported(self):
        result = extract_syllabus_structure("Unit 1: Foundations\nTopic One, unclear continuation")
        self.assertEqual(result["units"][0]["topics"], ["Topic One, unclear continuation"])
        self.assertEqual(result["findings"][0]["kind"], "topic_boundary_review")


if __name__ == "__main__":
    unittest.main()
