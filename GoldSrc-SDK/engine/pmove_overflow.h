#pragma once

struct PMoveOverflow
{
	unsigned long long physentHits = 0;
	unsigned long long visentDrops = 0;
	unsigned long long moveentDrops = 0;

	void Report( const char* source );

private:
	double m_nextReportTime = 0.0;
};
