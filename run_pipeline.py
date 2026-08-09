import os
import sys

# Add root directory to python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atlas.coordinator.coordinator import WorkflowCoordinator
from atlas.research.ingest import ResearchIngester

def main():
    print("Initializing WorkflowCoordinator...")
    book_dir = os.path.abspath(os.path.join("books", "RebuildingStrengthAfterDivorce"))
    coordinator = WorkflowCoordinator(book_dir)
    
    # 1. Run Research (Ingest reference documents we wrote)
    print("\n=== STEP 1: INGESTING RESEARCH ===")
    ingester = ResearchIngester(coordinator.mem)
    research_dir = os.path.join(book_dir, "research")
    chunks = ingester.ingest_directory(research_dir)
    print(f"Research ingestion complete. Loaded {chunks} text segments into vector knowledge base.")
    
    # Update stage to research
    coordinator.progress["stage"] = "research"
    coordinator.save_progress()

    # 2. Run Market Research and outline creation
    print("\n=== STEP 2: MARKET RESEARCH & OUTLINE GENERATION ===")
    topic = "Rebuilding Strength After Divorce"
    desc = ("A practical self-help book for men recovering from divorce. "
            "Explains how beginning a gym routine can rebuild confidence, "
            "improve physical health, restore daily structure, and support emotional recovery "
            "over approximately 90 days. Includes realistic fitness advice, nutrition basics, "
            "habit formation, recovery strategies, and evidence-informed psychological principles. "
            "Practical, encouraging tone, avoiding unrealistic guarantees, providing exercises and checklists.")
    
    print(f"Running market research for topic: '{topic}'...")
    coordinator.run_market_research(topic, desc)
    
    print("Generating outline...")
    coordinator.generate_outline()
    print("Outline generation complete.")

    # 3. Start writing section by section
    print("\n=== STEP 3: WRITING SECTION BY SECTION ===")
    # Let's write the first 2 sections to start writing section by section
    coordinator.run_writing_phase(autonomous=False, max_sections=2)
    print("Writing phase complete for the first two sections.")

if __name__ == "__main__":
    main()
